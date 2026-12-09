import os
import requests

ENDPOINT_SECOP_INTEGRADO = "https://www.datos.gov.co/resource/rpmr-utcd.json"
ENDPOINT_PROVEEDORES_S2 = "https://www.datos.gov.co/resource/qmzu-gj57.json"

class SecopClient:
    def __init__(self, timeout: int = 25):
        self.timeout = timeout
        self.headers = {}
        app_token = os.getenv("SOCRATA_APP_TOKEN")
        if app_token:
            self.headers["X-App-Token"] = app_token

    @staticmethod
    def _escapar_soql(texto: str) -> str:
        return texto.replace("'", "''").strip().upper()

    @staticmethod
    def _filtro_estado_soql(solo_adjudicado_celebrado: bool) -> str:
        if not solo_adjudicado_celebrado:
            return ""
        return "(upper(estado_del_proceso) like '%ADJUDICAD%' OR upper(estado_del_proceso) like '%CELEBRAD%')"

    def _get(self, url: str, params: dict) -> list[dict]:
        resp = requests.get(url, params=params, headers=self.headers, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def buscar_contratos_por_nit(
        self, nit_base: str, solo_adjudicado_celebrado: bool = True, limite: int = 500
    ) -> list[dict]:
        if not nit_base:
            return []
        condiciones = [f"documento_proveedor like '{self._escapar_soql(nit_base)}%'"]
        filtro_estado = self._filtro_estado_soql(solo_adjudicado_celebrado)
        if filtro_estado:
            condiciones.append(filtro_estado)
        where = " AND ".join(condiciones)
        return self._get(ENDPOINT_SECOP_INTEGRADO, {"$where": where, "$limit": limite})

    def buscar_contratos_por_palabras(
        self, tokens: list[str], solo_adjudicado_celebrado: bool = True, limite: int = 500
    ) -> list[dict]:
        tokens_relevantes = [t for t in tokens if len(t) >= 4][:3]
        if not tokens_relevantes:
            return []
        condiciones = [
            f"upper(nom_raz_social_contratista) like '%{self._escapar_soql(t)}%'"
            for t in tokens_relevantes
        ]
        filtro_estado = self._filtro_estado_soql(solo_adjudicado_celebrado)
        if filtro_estado:
            condiciones.append(filtro_estado)
        where = " AND ".join(condiciones)
        return self._get(ENDPOINT_SECOP_INTEGRADO, {"$where": where, "$limit": limite})

    def buscar_proveedores_secop2(self, nit_base: str = "", nombre: str = "", limite: int = 300) -> list[dict]:
        condiciones = []
        if nit_base:
            condiciones.append(f"nit like '{self._escapar_soql(nit_base)}%'")
        if nombre:
            condiciones.append(f"upper(nombre) like '%{self._escapar_soql(nombre)}%'")
        if not condiciones:
            return []
        where = " OR ".join(condiciones)
        return self._get(ENDPOINT_PROVEEDORES_S2, {"$where": where, "$limit": limite})