import hashlib
import json
import sqlite3
import time
from typing import Any

CACHE_VERSION = "v10_urls_secop"


class CacheManager:
    """Almacena respuestas de la API en SQLite para acelerar búsquedas repetidas."""

    def __init__(self, db_path: str = "secop_cache.sqlite3", ttl_segundos: int = 86400):
        self.db_path = db_path
        self.ttl = ttl_segundos
        self._inicializar_tabla()

    def _conectar(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path, timeout=10)

    def _inicializar_tabla(self):
        with self._conectar() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS api_cache (
                    query_hash TEXT PRIMARY KEY,
                    endpoint TEXT NOT NULL,
                    respuesta_json TEXT NOT NULL,
                    timestamp REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS nit_historial (
                    nit_texto TEXT PRIMARY KEY,
                    ultimo_uso REAL NOT NULL
                )
                """
            )
            conn.commit()

    @staticmethod
    def _generar_hash(endpoint: str, params: dict) -> str:
        payload = json.dumps(
            {"v": CACHE_VERSION, "url": endpoint, "params": params}, sort_keys=True
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def obtener(self, endpoint: str, params: dict) -> list[dict] | None:
        llave = self._generar_hash(endpoint, params)
        ahora = time.time()
        with self._conectar() as conn:
            fila = conn.execute(
                "SELECT respuesta_json, timestamp FROM api_cache WHERE query_hash = ?",
                (llave,),
            ).fetchone()

            if not fila:
                return None

            respuesta_json, ts = fila
            if (ahora - ts) > self.ttl:
                conn.execute("DELETE FROM api_cache WHERE query_hash = ?", (llave,))
                conn.commit()
                return None

            return json.loads(respuesta_json)

    def guardar(self, endpoint: str, params: dict, datos: list[dict[str, Any]]):
        llave = self._generar_hash(endpoint, params)
        with self._conectar() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO api_cache (query_hash, endpoint, respuesta_json, timestamp)
                VALUES (?, ?, ?, ?)
                """,
                (llave, endpoint, json.dumps(datos, ensure_ascii=False), time.time()),
            )
            conn.commit()

    def limpiar_todo(self):
        with self._conectar() as conn:
            conn.execute("DELETE FROM api_cache")
            conn.commit()

    def guardar_nit_historial(self, nit_texto: str):
        nit_limpio = str(nit_texto or "").strip()
        if not nit_limpio:
            return
        with self._conectar() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO nit_historial (nit_texto, ultimo_uso)
                VALUES (?, ?)
                """,
                (nit_limpio, time.time()),
            )
            conn.commit()

    def obtener_nits_historial(self, limite: int = 30) -> list[str]:
        with self._conectar() as conn:
            filas = conn.execute(
                """
                SELECT nit_texto FROM nit_historial
                ORDER BY ultimo_uso DESC
                LIMIT ?
                """,
                (limite,),
            ).fetchall()
        return [fila[0] for fila in filas]