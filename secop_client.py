import os
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from cache_manager import CacheManager
from normalizador import es_nit_consulta_valido, es_texto_consorcio, normalizar_nombre_texto

ENDPOINT_SECOP_INTEGRADO = "https://www.datos.gov.co/resource/rpmr-utcd.json"
ENDPOINT_CONTRATOS_S2 = "https://www.datos.gov.co/resource/jbjy-vk9h.json"
ENDPOINT_PROCESOS_S2 = "https://www.datos.gov.co/resource/p6dx-8zbt.json"
ENDPOINT_PROVEEDORES_S2 = "https://www.datos.gov.co/resource/qmzu-gj57.json"
ENDPOINT_GRUPOS_S2 = "https://www.datos.gov.co/resource/ceth-n4bn.json"

MODO_VIGENTES_CUMPLIDOS = "VIGENTES_Y_CUMPLIDOS"
MODO_SOLO_VIGENTES = "SOLO_VIGENTES"
MODO_SOLO_CUMPLIDOS = "SOLO_CUMPLIDOS"
MODO_TODOS = "TODOS"


class SecopClient:
    def __init__(self, timeout: int = 25, usar_cache: bool = True):
        self.timeout = timeout
        self.cache = CacheManager() if usar_cache else None
        self.session = self._crear_sesion()
        self.hubo_truncamiento = False

    def reiniciar_estado_consulta(self):
        self.hubo_truncamiento = False

    def _crear_sesion(self) -> requests.Session:
        sesion = requests.Session()
        estrategia_reintento = Retry(
            total=3,
            backoff_factor=0.8,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET"],
        )
        adapter = HTTPAdapter(max_retries=estrategia_reintento)
        sesion.mount("https://", adapter)
        sesion.mount("http://", adapter)

        app_token = os.getenv("SOCRATA_APP_TOKEN")
        if app_token:
            sesion.headers.update({"X-App-Token": app_token})
        return sesion

    @staticmethod
    def _escapar_soql(texto: str) -> str:
        return texto.replace("'", "''").strip().upper()

    @staticmethod
    def _es_nit_valido_consulta(nit_base: str) -> bool:
        return es_nit_consulta_valido(nit_base)

    @staticmethod
    def _es_nombre_consorcio_valido(nombre: str, longitud_minima: int = 3) -> bool:
        nom = str(nombre or "").strip().upper()
        if len(nom) < longitud_minima:
            return False
        if nom in ("NA", "N/A", "NONE"):
            return False
        return not any(bad in nom for bad in ("NO DEFINIDO", "NO PROVISTO", "SIN DEFINIR"))

    @staticmethod
    def _dividir_lotes(items: list[str], tamano: int = 10) -> list[list[str]]:
        return [items[i : i + tamano] for i in range(0, len(items), tamano)]

    @staticmethod
    def _formatear_nit_con_puntos(nit_base: str) -> str:
        digitos = "".join(c for c in str(nit_base) if c.isdigit())
        if len(digitos) < 4:
            return digitos
        partes = []
        while len(digitos) > 3:
            partes.append(digitos[-3:])
            digitos = digitos[:-3]
        if digitos:
            partes.append(digitos)
        return ".".join(reversed(partes))

    @classmethod
    def _condiciones_like_nits(cls, campo: str, nits: list[str]) -> list[str]:
        """Genera condiciones SoQL LIKE con y sin puntos para una lista de NITs válidos."""
        conds = []
        vistos = set()
        for nit in nits:
            digitos = "".join(c for c in str(nit) if c.isdigit())
            if not cls._es_nit_valido_consulta(digitos):
                continue
            variantes = [digitos]
            nit_puntos = cls._formatear_nit_con_puntos(digitos)
            if nit_puntos and nit_puntos != digitos:
                variantes.append(nit_puntos)
            for v in variantes:
                if v not in vistos:
                    vistos.add(v)
                    conds.append(f"{campo} like '{cls._escapar_soql(v)}%'")
        return conds

    @staticmethod
    def _filtro_estado_secop1(modo_estado: str) -> str:
        vigentes = "(upper(estado_del_proceso) like '%ADJUDICAD%' OR upper(estado_del_proceso) like '%CELEBRAD%')"
        cumplidos = (
            "((upper(estado_del_proceso) like '%LIQUIDAD%' "
            "OR upper(estado_del_proceso) like '%TERMINAD%' "
            "OR upper(estado_del_proceso) like '%CERRAD%') "
            "AND upper(estado_del_proceso) not like '%ANORMAL%')"
        )
        if modo_estado == MODO_SOLO_VIGENTES:
            return vigentes
        if modo_estado == MODO_SOLO_CUMPLIDOS:
            return cumplidos
        if modo_estado == MODO_VIGENTES_CUMPLIDOS:
            return f"({vigentes} OR {cumplidos})"
        return ""

    @staticmethod
    def _filtro_estado_secop2(modo_estado: str) -> str:
        vigentes = (
            "(upper(estado_contrato) like '%CELEBRAD%' "
            "OR upper(estado_contrato) like '%EJECUCI%' "
            "OR upper(estado_contrato) like '%APROBA%' "
            "OR upper(estado_contrato) like '%MODIFICAD%' "
            "OR upper(estado_contrato) like '%SUSPENDID%' "
            "OR upper(estado_contrato) like '%ADJUDICAD%' "
            "OR upper(estado_contrato) like '%ENVIADO PROVEEDOR%' "
            "OR upper(estado_contrato) like '%CEDID%' "
            "OR upper(estado_contrato) like '%PRORROGAD%' "
            "OR upper(estado_contrato) like '%ACTIV%')"
        )
        cumplidos = (
            "((upper(estado_contrato) like '%TERMINAD%' "
            "OR upper(estado_contrato) like '%LIQUIDAD%' "
            "OR upper(estado_contrato) like '%CERRAD%') "
            "AND upper(estado_contrato) not like '%ANORMAL%')"
        )
        if modo_estado == MODO_SOLO_VIGENTES:
            return vigentes
        if modo_estado == MODO_SOLO_CUMPLIDOS:
            return cumplidos
        if modo_estado == MODO_VIGENTES_CUMPLIDOS:
            return f"({vigentes} OR {cumplidos})"
        return ""

    @staticmethod
    def _filtro_estado_procesos_secop2(modo_estado: str) -> str:
        vigentes = "(upper(adjudicado) = 'SI' OR upper(estado_resumen) like '%ADJUDICAD%')"
        cumplidos = (
            "((upper(estado_resumen) like '%TERMINAD%' "
            "OR upper(estado_resumen) like '%LIQUIDAD%' "
            "OR upper(estado_resumen) like '%CERRAD%') "
            "AND upper(estado_resumen) not like '%ANORMAL%')"
        )
        if modo_estado == MODO_SOLO_VIGENTES:
            return vigentes
        if modo_estado == MODO_SOLO_CUMPLIDOS:
            return cumplidos
        if modo_estado == MODO_VIGENTES_CUMPLIDOS:
            return f"({vigentes} OR {cumplidos})"
        return ""

    def _get_paginado(
        self,
        url: str,
        where: str = "",
        q_text: str = "",
        select: str = "",
        max_registros: int = 5000,
    ) -> list[dict]:
        params_cache = {"where": where, "q": q_text, "select": select, "max": max_registros}
        if self.cache:
            en_cache = self.cache.obtener(url, params_cache)
            if en_cache is not None:
                if len(en_cache) >= max_registros:
                    self.hubo_truncamiento = True
                return en_cache

        resultados = []
        tamano_pagina = 1000
        offset = 0
        ultima_pagina_completa = False

        while offset < max_registros:
            limite_actual = min(tamano_pagina, max_registros - offset)
            params = {
                "$limit": limite_actual,
                "$offset": offset,
                "$order": ":id",
            }
            if where:
                params["$where"] = where
            if q_text:
                params["$q"] = q_text
            if select:
                params["$select"] = select

            resp = self.session.get(url, params=params, timeout=self.timeout)
            resp.raise_for_status()
            lote = resp.json()
            if not lote:
                ultima_pagina_completa = False
                break
            resultados.extend(lote)
            if len(lote) < limite_actual:
                ultima_pagina_completa = False
                break
            ultima_pagina_completa = True
            offset += tamano_pagina

        if ultima_pagina_completa and len(resultados) >= max_registros:
            self.hubo_truncamiento = True

        if self.cache:
            self.cache.guardar(url, params_cache, resultados)
        return resultados

    def buscar_grupos_integrante_secop2(self, nit_base: str) -> list[dict]:
        """Consulta SECOP II - Grupos de Proveedores (ceth-n4bn) por nit_participante."""
        if not self._es_nit_valido_consulta(nit_base):
            return []
        conds_nit = self._condiciones_like_nits("nit_participante", [nit_base])
        if not conds_nit:
            return []
        return self._get_paginado(
            ENDPOINT_GRUPOS_S2,
            where=" OR ".join(conds_nit),
            max_registros=3000,
        )

    def buscar_secop1_por_nit_y_consorcios(
        self,
        nit_base: str,
        modo_estado: str = MODO_VIGENTES_CUMPLIDOS,
        incluir_individual: bool = True,
        nits_consorcios: list[str] | None = None,
        nombres_consorcios: list[str] | None = None,
        max_registros: int = 5000,
    ) -> list[dict]:
        nits_a_buscar = []
        if incluir_individual and self._es_nit_valido_consulta(nit_base):
            nits_a_buscar.append(nit_base)
        for nit_c in (nits_consorcios or []):
            if self._es_nit_valido_consulta(nit_c):
                nits_a_buscar.append(nit_c)

        conds_nits = self._condiciones_like_nits("documento_proveedor", nits_a_buscar)

        nombres_limpios = []
        vistos_nom = set()
        for nombre in (nombres_consorcios or []):
            if not self._es_nombre_consorcio_valido(nombre, longitud_minima=8) and not es_texto_consorcio(nombre):
                continue
            esc_orig = self._escapar_soql(nombre)
            if esc_orig and esc_orig not in vistos_nom:
                vistos_nom.add(esc_orig)
                nombres_limpios.append(esc_orig)
            esc_norm = self._escapar_soql(normalizar_nombre_texto(nombre))
            if esc_norm and esc_norm not in vistos_nom:
                vistos_nom.add(esc_norm)
                nombres_limpios.append(esc_norm)

        if not conds_nits and not nombres_limpios:
            return []

        filtro_estado = self._filtro_estado_secop1(modo_estado)
        campos = (
            "estado_del_proceso, numero_de_proceso, nom_raz_social_contratista, "
            "nombre_de_la_entidad, valor_contrato, departamento_entidad, documento_proveedor, url_contrato"
        )
        acumulado = []

        for lote_nits in self._dividir_lotes(conds_nits, tamano=15):
            condiciones = ["origen = 'SECOPI'", f"({' OR '.join(lote_nits)})"]
            if filtro_estado:
                condiciones.append(filtro_estado)
            acumulado.extend(
                self._get_paginado(
                    ENDPOINT_SECOP_INTEGRADO,
                    where=" AND ".join(condiciones),
                    select=campos,
                    max_registros=max_registros,
                )
            )

        for lote_nombres in self._dividir_lotes(nombres_limpios, tamano=10):
            lista_in = ", ".join(f"'{n}'" for n in lote_nombres)
            condiciones = ["origen = 'SECOPI'", f"upper(nom_raz_social_contratista) in ({lista_in})"]
            if filtro_estado:
                condiciones.append(filtro_estado)
            acumulado.extend(
                self._get_paginado(
                    ENDPOINT_SECOP_INTEGRADO,
                    where=" AND ".join(condiciones),
                    select=campos,
                    max_registros=max_registros,
                )
            )

        return acumulado

    def buscar_contratos_secop2_por_nits_y_nombres(
        self,
        nits_base: list[str],
        nombres_consorcios: list[str],
        modo_estado: str = MODO_VIGENTES_CUMPLIDOS,
        max_registros: int = 5000,
        codigos_proveedores: list[str] | None = None,
    ) -> list[dict]:
        """Consulta Contratos Electrónicos SECOP II por NIT, código de proveedor/grupo y nombre."""
        conds_nits = self._condiciones_like_nits("documento_proveedor", list(dict.fromkeys(nits_base)))
        codigos_validos = [
            self._escapar_soql(c)
            for c in dict.fromkeys(codigos_proveedores or [])
            if str(c or "").strip().isdigit()
        ]
        nombres_validos = [
            self._escapar_soql(n)
            for n in dict.fromkeys(nombres_consorcios)
            if self._es_nombre_consorcio_valido(n, longitud_minima=8)
        ]

        if not conds_nits and not codigos_validos and not nombres_validos:
            return []

        filtro_estado = self._filtro_estado_secop2(modo_estado)
        campos = (
            "proceso_de_compra, id_contrato, estado_contrato, documento_proveedor, "
            "proveedor_adjudicado, nombre_entidad, codigo_proveedor, es_grupo, "
            "nombre_representante_legal, urlproceso"
        )
        acumulado = []

        # 1. Consulta por NIT (empresa directa + consorcios con NIT válido propio)
        for lote_nits in self._dividir_lotes(conds_nits, tamano=15):
            conds = [f"({' OR '.join(lote_nits)})"]
            if filtro_estado:
                conds.append(filtro_estado)
            acumulado.extend(
                self._get_paginado(
                    ENDPOINT_CONTRATOS_S2,
                    where=" AND ".join(conds),
                    select=campos,
                    max_registros=max_registros,
                )
            )

        # 2. Consulta exacta por codigo_proveedor (= codigo_grupo en ceth-n4bn / codigo en qmzu-gj57)
        for lote_cods in self._dividir_lotes(codigos_validos, tamano=20):
            lista_in = ", ".join(f"'{c}'" for c in lote_cods)
            conds = [f"codigo_proveedor in ({lista_in})"]
            if filtro_estado:
                conds.append(filtro_estado)
            acumulado.extend(
                self._get_paginado(
                    ENDPOINT_CONTRATOS_S2,
                    where=" AND ".join(conds),
                    select=campos,
                    max_registros=max_registros,
                )
            )

        # 3. Respaldo por nombre solo si fue provisto explícitamente
        for lote_nombres in self._dividir_lotes(nombres_validos, tamano=10):
            lista_in = ", ".join(f"'{n}'" for n in lote_nombres)
            conds = [f"upper(proveedor_adjudicado) in ({lista_in})"]
            if filtro_estado:
                conds.append(filtro_estado)
            acumulado.extend(
                self._get_paginado(
                    ENDPOINT_CONTRATOS_S2,
                    where=" AND ".join(conds),
                    select=campos,
                    max_registros=max_registros,
                )
            )

        return acumulado

    def buscar_procesos_adjudicados_secop2_por_nits_y_nombres(
        self,
        nits_base: list[str],
        nombres_consorcios: list[str],
        max_registros: int = 5000,
        codigos_proveedores: list[str] | None = None,
        modo_estado: str = MODO_VIGENTES_CUMPLIDOS,
    ) -> list[dict]:
        """Consulta Procesos SECOP II por NIT y código de proveedor/grupo filtrando por estado."""
        conds_nits = self._condiciones_like_nits(
            "nit_del_proveedor_adjudicado", list(dict.fromkeys(nits_base))
        )
        codigos_validos = [
            self._escapar_soql(c)
            for c in dict.fromkeys(codigos_proveedores or [])
            if str(c or "").strip().isdigit()
        ]
        nombres_validos = [
            self._escapar_soql(n)
            for n in dict.fromkeys(nombres_consorcios)
            if self._es_nombre_consorcio_valido(n, longitud_minima=8)
        ]

        if not conds_nits and not codigos_validos and not nombres_validos:
            return []

        filtro_estado = self._filtro_estado_procesos_secop2(modo_estado)
        campos = (
            "id_del_proceso, id_contrato, adjudicado, estado_resumen, estado_del_procedimiento, "
            "fase, estado_de_apertura_del_proceso, nit_del_proveedor_adjudicado, "
            "nombre_del_proveedor, entidad, codigoproveedor, urlproceso"
        )
        acumulado = []

        for lote_nits in self._dividir_lotes(conds_nits, tamano=15):
            conds = [f"({' OR '.join(lote_nits)})"]
            if filtro_estado:
                conds.append(filtro_estado)
            acumulado.extend(
                self._get_paginado(
                    ENDPOINT_PROCESOS_S2,
                    where=" AND ".join(conds),
                    select=campos,
                    max_registros=max_registros,
                )
            )

        for lote_cods in self._dividir_lotes(codigos_validos, tamano=20):
            lista_in = ", ".join(f"'{c}'" for c in lote_cods)
            conds = [f"codigoproveedor in ({lista_in})"]
            if filtro_estado:
                conds.append(filtro_estado)
            acumulado.extend(
                self._get_paginado(
                    ENDPOINT_PROCESOS_S2,
                    where=" AND ".join(conds),
                    select=campos,
                    max_registros=max_registros,
                )
            )

        for lote_nombres in self._dividir_lotes(nombres_validos, tamano=10):
            lista_in = ", ".join(f"'{n}'" for n in lote_nombres)
            conds = [f"upper(nombre_del_proveedor) in ({lista_in})"]
            if filtro_estado:
                conds.append(filtro_estado)
            acumulado.extend(
                self._get_paginado(
                    ENDPOINT_PROCESOS_S2,
                    where=" AND ".join(conds),
                    select=campos,
                    max_registros=max_registros,
                )
            )

        return acumulado

    def buscar_proveedores_secop2(self, nits_base: list[str]) -> list[dict]:
        conds_nits = self._condiciones_like_nits("nit", list(dict.fromkeys(nits_base)))
        if not conds_nits:
            return []
        acumulado = []
        for lote_nits in self._dividir_lotes(conds_nits, tamano=15):
            acumulado.extend(
                self._get_paginado(
                    ENDPOINT_PROVEEDORES_S2,
                    where=" OR ".join(lote_nits),
                    max_registros=3000,
                )
            )
        return acumulado

    def limpiar_cache(self):
        if self.cache:
            self.cache.limpiar_todo()