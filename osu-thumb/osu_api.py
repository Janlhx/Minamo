"""Cliente de osu! API v2 -> dict listo para render.py.

Credenciales: OSU_CLIENT_ID y OSU_CLIENT_SECRET (osu.ppy.sh -> Configuración -> OAuth -> Nueva aplicación;
la URL de callback puede ser cualquiera, p. ej. http://localhost). Se usa client_credentials con scope "public".

Se fija el header x-api-version (formato nuevo de scores: statistics great/ok/meh/miss, mods como objetos), pero el
código también entiende el formato legacy (count_100, mods como strings) por si cambia.
"""
import os
import re
import threading
import time
import requests

API = "https://osu.ppy.sh/api/v2"
API_VERSION = "20220705"

_SCORE_URL_RE = re.compile(r"osu\.ppy\.sh/scores/(?:osu/)?(\d+)", re.IGNORECASE)
_BEATMAP_URL_RE = re.compile(r"osu\.ppy\.sh/(?:beatmaps/|b/|beatmapsets/\d+#osu/)(\d+)", re.IGNORECASE)


class OsuAPIError(Exception):
    """Error 'esperable' (score no encontrado, no pasado, etc.) con un mensaje apto para mostrar al usuario."""


def parse_score_id(value: str | int) -> int:
    """Acepta un score_id numérico o un enlace https://osu.ppy.sh/scores/<id>."""
    if isinstance(value, int):
        return value
    s = str(value).strip()
    if s.isdigit():
        return int(s)
    m = _SCORE_URL_RE.search(s)
    if m:
        return int(m.group(1))
    raise OsuAPIError("No entendí ese score. Pasa un ID numérico o un link de osu.ppy.sh/scores/<id>.")


def parse_beatmap_id(value: str | int) -> int:
    """Acepta un beatmap_id numérico o un enlace de osu! (beatmapsets/...#osu/<id>, /b/<id>, /beatmaps/<id>)."""
    if isinstance(value, int):
        return value
    s = str(value).strip()
    if s.isdigit():
        return int(s)
    m = _BEATMAP_URL_RE.search(s)
    if m:
        return int(m.group(1))
    raise OsuAPIError("No entendí ese beatmap. Pasa un ID numérico o un link válido de osu.ppy.sh.")


class OsuAPI:
    def __init__(self, client_id=None, client_secret=None):
        self.cid = client_id if client_id is not None else os.environ.get("OSU_CLIENT_ID")
        self.secret = client_secret if client_secret is not None else os.environ.get("OSU_CLIENT_SECRET")
        if not self.cid or not self.secret:
            raise OsuAPIError("Faltan OSU_CLIENT_ID o OSU_CLIENT_SECRET en el entorno o archivo .env.")
        self._token, self._exp = None, 0.0
        self._lock = threading.Lock()
        self._session = requests.Session()
        self.last_raw = {}  # último score/usuario/mapa crudo, para depurar con try_api.py --dump

    # ---------- HTTP ----------
    def _headers(self):
        with self._lock:
            if time.time() > self._exp - 60:
                r = self._session.post(
                    "https://osu.ppy.sh/oauth/token",
                    json={
                        "client_id": int(self.cid),
                        "client_secret": self.secret,
                        "grant_type": "client_credentials",
                        "scope": "public",
                    },
                    timeout=15,
                )
                r.raise_for_status()
                j = r.json()
                self._token = j["access_token"]
                self._exp = time.time() + float(j["expires_in"])
            token = self._token
        return {"Authorization": f"Bearer {token}", "x-api-version": API_VERSION, "Accept": "application/json"}

    def _get(self, path, **params):
        r = self._session.get(f"{API}{path}", headers=self._headers(), params=params, timeout=15)
        if r.status_code == 404:
            raise OsuAPIError("No encontré eso en osu! (¿id o usuario incorrecto?)")
        r.raise_for_status()
        return r.json()

    def _bytes(self, url: str) -> bytes:
        if url.startswith("/"):
            url = "https://osu.ppy.sh" + url
        r = self._session.get(url, timeout=20)
        r.raise_for_status()
        return r.content

    def _calc_stars(self, beatmap_id: int, raw_mods: list, fallback: float) -> float:
        calc_mods = [m for m in raw_mods if (m["acronym"] if isinstance(m, dict) else m) != "CL"]
        if not calc_mods:
            return fallback
        try:
            r = self._session.post(
                f"{API}/beatmaps/{beatmap_id}/attributes",
                headers=self._headers(),
                json={"mods": calc_mods, "ruleset": "osu"},
                timeout=15,
            )
            r.raise_for_status()
            return float(r.json()["attributes"]["star_rating"])
        except Exception:
            return fallback

    def download_osu_file(self, beatmap_id: int) -> bytes:
        """Descarga el archivo .osu crudo desde osu.ppy.sh/osu/<id> (para calcular pp con rosu-pp-py)."""
        r = self._session.get(f"https://osu.ppy.sh/osu/{beatmap_id}", timeout=20)
        if r.status_code == 404:
            raise OsuAPIError("No se encontró el archivo .osu de ese mapa.")
        r.raise_for_status()
        return r.content

    def get_beatmap_by_checksum(self, md5_hash: str) -> dict:
        """Busca un beatmap por su hash MD5 (usado al leer replays .osr)."""
        return self._get("/beatmaps/lookup", checksum=md5_hash)

    def get_user(self, username: str) -> dict:
        return self._get(f"/users/{username}/osu", key="username")

    # ---------- Puntos de entrada ----------
    def thumbnail_data(self, score_ref: int | str) -> dict:
        """Por id de score o URL (https://osu.ppy.sh/scores/<id>)."""
        score_id = parse_score_id(score_ref)
        return self._to_data(self._get(f"/scores/{score_id}"))

    def thumbnail_data_user(
        self,
        username: str,
        kind: str = "recent",
        index: int = 0,
        beatmap_id: int | str | None = None,
        include_fails: bool = False,
    ) -> dict:
        """Por usuario: kind = 'recent' | 'best'. Con beatmap_id usa el mejor score de ese usuario en ese mapa."""
        user = self._get(f"/users/{username}/osu", key="username")
        if beatmap_id is not None:
            bm_id = parse_beatmap_id(beatmap_id)
            s = self._get(f"/beatmaps/{bm_id}/scores/users/{user['id']}", mode="osu")["score"]
        else:
            lst = self._get(
                f"/users/{user['id']}/scores/{kind}",
                mode="osu",
                limit=1,
                offset=index,
                include_fails=1 if include_fails else 0,
            )
            if not lst:
                raise OsuAPIError(f"{user['username']} no tiene scores ({kind}) en esa posición.")
            s = lst[0]
        return self._to_data(s, user_hint=user)

    # ---------- Conversión ----------
    def _fetch_beatmap_bg(self, bs: dict, beatmapset_id: int | None = None) -> bytes:
        """Descarga el background real (fullsize/raw, 16:9) evitando el recorte ultra-ancho de cover@2x."""
        covers = bs.get("covers") or {}
        bs_id = beatmapset_id or bs.get("id")
        candidates = [
            covers.get("raw"),
            covers.get("fullsize"),
            f"https://assets.ppy.sh/beatmaps/{bs_id}/covers/raw.jpg" if bs_id else None,
            f"https://assets.ppy.sh/beatmaps/{bs_id}/covers/fullsize.jpg" if bs_id else None,
            covers.get("cover@2x"),
            covers.get("cover"),
        ]
        last_err = None
        for url in candidates:
            if not url:
                continue
            try:
                return self._bytes(url)
            except Exception as exc:
                last_err = exc
        raise last_err or OsuAPIError("No se pudo descargar el fondo del mapa.")

    def _to_data(self, s: dict, user_hint: dict | None = None) -> dict:
        self.last_raw = {"score": s}
        if s.get("passed") is False:
            raise OsuAPIError("Ese score no está pasado (no tiene miniatura).")

        bm = s.get("beatmap") or self._get(f"/beatmaps/{s['beatmap_id']}")
        bs = s.get("beatmapset") or bm.get("beatmapset") or self._get(f"/beatmapsets/{bm['beatmapset_id']}")
        uid = s.get("user_id") or (s.get("user") or {}).get("id") or (user_hint or {}).get("id")
        if not uid:
            raise OsuAPIError("La respuesta de osu! no trajo el usuario del score.")
        user = self._get(f"/users/{uid}/osu")  # aquí están país, country_rank y global_rank
        self.last_raw.update(
            beatmap=bm,
            beatmapset={k: bs.get(k) for k in ("title", "artist", "creator", "covers")},
            user={k: user.get(k) for k in ("id", "username", "avatar_url", "country", "country_code", "statistics")},
        )

        # mods: strings (legacy) o dicts con "acronym" (+ settings) en el formato nuevo
        raw_mods = s.get("mods", [])
        mods = [m["acronym"] if isinstance(m, dict) else m for m in raw_mods]
        shown = [m for m in mods if m != "CL"]  # CL = Classic, no se muestra

        stars = self._calc_stars(bm["id"], raw_mods, float(bm["difficulty_rating"]))

        st = s.get("statistics", {})
        g = lambda new, old: int(st.get(new, st.get(old, 0)) or 0)
        n300 = g("great", "count_300")
        n100, n50, nmiss = g("ok", "count_100"), g("meh", "count_50"), g("miss", "count_miss")
        fc = bool(s.get("is_perfect_combo") or s.get("legacy_perfect") or s.get("perfect"))
        country_code = (user.get("country_code") or "").upper()
        country = (user.get("country") or {}).get("name") or country_code
        stats = user.get("statistics") or {}

        raw_pp = s.get("pp")
        pp = float(raw_pp) if raw_pp is not None and float(raw_pp) > 0 else None
        pp_estimated = False
        if pp is None:
            # Si el mapa no tiene pp oficial (loved/unranked/score viejo), intentamos estimar con rosu-pp-py
            pp_est = self._estimate_pp(bm["id"], shown, n300, n100, n50, nmiss, s.get("max_combo"))
            if pp_est is not None:
                pp, pp_estimated = pp_est, True

        return dict(
            title=bs["title"],
            artist=bs["artist"],
            diff_name=bm["version"],
            mapper=bs["creator"],
            stars=stars,
            pp=pp,
            pp_estimated=pp_estimated,
            accuracy=float(s["accuracy"]) * 100,
            rank=s["rank"],
            fc=fc,
            n300=n300,
            n100=n100,
            n50=n50,
            nmiss=nmiss,
            combo=s.get("max_combo"),
            max_combo=bm.get("max_combo"),
            mods=shown,
            username=user["username"],
            country=country,
            country_code=country_code,
            country_rank=stats.get("country_rank") or 0,
            global_rank=stats.get("global_rank") or 0,
            cover=self._fetch_beatmap_bg(bs, bm.get("beatmapset_id")),
            avatar=self._bytes(user["avatar_url"]),
        )

    def _estimate_pp(
        self,
        beatmap_id: int,
        mods: list[str],
        n300: int,
        n100: int,
        n50: int,
        nmiss: int,
        combo: int | None,
    ) -> float | None:
        try:
            from replay_parser import calc_pp_with_rosu
            osu_bytes = self.download_osu_file(beatmap_id)
            res = calc_pp_with_rosu(osu_bytes, mods=mods, n300=n300, n100=n100, n50=n50, nmiss=nmiss, combo=combo)
            return res["pp"] if res else None
        except Exception:
            return None
