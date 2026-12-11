import pandas as pd
from normalizador import (
    es_nit_consulta_valido,
    es_texto_consorcio,
    limpiar_nit,
    normalizar_nombre_texto,
)
from secop_client import (
    SecopClient,
    MODO_VIGENTES_CUMPLIDOS,
    MODO_SOLO_VIGENTES,
    MODO_SOLO_CUMPLIDOS,
    MODO_TODOS,
)

ALCANCE_AMBOS = "AMBOS"
ALCANCE_INDIVIDUAL = "INDIVIDUAL"
ALCANCE_CONSORCIOS = "CONSORCIOS"

VALORES_VACIOS_SECOP = {"NO DEFINIDO", "NO PROVISTO", "N/A", "NA", "NONE", "SIN DEFINIR", ""}


class BuscadorSimilitudSecop:
    def __init__(self):
        self.client = SecopClient()

    @staticmethod
    def _es_valor_valido(texto: str) -> bool:
        return str(texto or "").strip().upper() not in VALORES_VACIOS_SECOP

    @staticmethod
    def _extraer_url(valor) -> str:
        if isinstance(valor, dict):
            url = str(valor.get("url") or "").strip()
        else:
            url = str(valor or "").strip()
        return url if url.startswith(("http://", "https://")) else ""

    @classmethod
    def _extraer_grupos_validos(cls, registros_grupos: list[dict], nit_base: str) -> list[dict]:
        """Extrae código de grupo, NIT (si es real) y nombre de cada consorcio/UT donde participa nit_base."""
        grupos_unicos = {}

        for g in registros_grupos:
            nit_part = str(g.get("nit_participante", "")).strip()
            es_integrante_confirmado = bool(nit_part and limpiar_nit(nit_part)["base"] == nit_base)

            if not es_integrante_confirmado:
                for k, v in g.items():
                    clave_low = k.lower()
                    if any(
                        tag in clave_low
                        for tag in (
                            "telefono",
                            "celular",
                            "correo",
                            "email",
                            "codigo",
                            "representante",
                            "grupo",
                            "consorcio",
                        )
                    ):
                        continue
                    if any(tag in clave_low for tag in ("participante", "integrante", "miembro")):
                        if limpiar_nit(str(v))["base"] == nit_base:
                            es_integrante_confirmado = True
                            break

            if not es_integrante_confirmado:
                continue

            codigo_grupo = str(g.get("codigo_grupo", "")).strip()

            nit_grupo_raw = ""
            nit_grupo_base = ""
            for clave in ("nit_grupo", "nit_del_grupo", "nit_consorcio", "nit"):
                val = str(g.get(clave, "")).strip()
                if not cls._es_valor_valido(val) or not es_nit_consulta_valido(val):
                    continue
                base_cand = limpiar_nit(val)["base"]
                if base_cand and base_cand != nit_base:
                    nit_grupo_raw = val
                    nit_grupo_base = base_cand
                    break

            nombre_grupo = ""
            for clave in ("nombre_grupo", "nombre_del_grupo", "nombre_consorcio", "nombre"):
                val = str(g.get(clave, "")).strip()
                if cls._es_valor_valido(val) and len(val) >= 3:
                    nombre_grupo = val
                    break

            if not codigo_grupo and not nit_grupo_base and not nombre_grupo:
                continue

            participacion = ""
            for clave in ("participacion", "porcentaje_de_participacion", "porcentaje_participacion"):
                val = str(g.get(clave, "")).strip()
                if cls._es_valor_valido(val):
                    participacion = val
                    break

            llave = codigo_grupo or normalizar_nombre_texto(nombre_grupo) or nit_grupo_base
            if llave not in grupos_unicos:
                grupos_unicos[llave] = {
                    "codigo_grupo": codigo_grupo,
                    "nit_grupo_raw": nit_grupo_raw,
                    "nit_grupo_base": nit_grupo_base,
                    "nombre_grupo": nombre_grupo,
                    "participacion": participacion,
                }

        return list(grupos_unicos.values())

    @staticmethod
    def _contrato_s2_coincide_modo(estado: str, modo_estado: str) -> bool:
        if modo_estado == MODO_TODOS:
            return True
        est_up = str(estado or "").strip().upper()
        es_vigente = any(
            k in est_up
            for k in (
                "CELEBRAD",
                "EJECUCI",
                "APROBA",
                "MODIFICAD",
                "SUSPENDID",
                "ADJUDICAD",
                "ENVIADO PROVEEDOR",
                "CEDID",
                "PRORROGAD",
                "ACTIV",
            )
        )
        es_cumplido = (
            any(k in est_up for k in ("TERMINAD", "LIQUIDAD", "CERRAD"))
            and "ANORMAL" not in est_up
        )
        if modo_estado == MODO_SOLO_VIGENTES:
            return es_vigente and not es_cumplido
        if modo_estado == MODO_SOLO_CUMPLIDOS:
            return es_cumplido
        if modo_estado == MODO_VIGENTES_CUMPLIDOS:
            return es_vigente or es_cumplido
        return True

    @staticmethod
    def _proceso_s2_coincide_modo(pr: dict, modo_estado: str) -> bool:
        if modo_estado == MODO_TODOS:
            return True
        adj = str(pr.get("adjudicado", "")).strip().upper()
        resumen = str(pr.get("estado_resumen", "")).strip().upper()
        proc_est = str(pr.get("estado_del_procedimiento", "")).strip().upper()
        fase = str(pr.get("fase", "")).strip().upper()

        es_vigente = (
            adj == "SI"
            or "ADJUDICAD" in resumen
            or "CONTRAT" in resumen
            or "CELEBRAD" in resumen
            or "EJECUCI" in resumen
        )
        texto_cierre = f"{resumen} {proc_est} {fase}"
        es_cumplido = (
            any(k in texto_cierre for k in ("LIQUIDAD", "TERMINAD", "CERRAD"))
            and "ANORMAL" not in texto_cierre
        )

        if modo_estado == MODO_SOLO_VIGENTES:
            return es_vigente
        if modo_estado == MODO_SOLO_CUMPLIDOS:
            return es_cumplido
        if modo_estado == MODO_VIGENTES_CUMPLIDOS:
            return es_vigente or es_cumplido
        return True

    def ejecutar_busqueda(
        self,
        nit_objetivo: str,
        modo_estado: str = MODO_VIGENTES_CUMPLIDOS,
        alcance_busqueda: str = ALCANCE_AMBOS,
    ) -> dict:
        self.client.reiniciar_estado_consulta()
        info_nit = limpiar_nit(nit_objetivo)
        nit_base = info_nit["base"]

        if not nit_base:
            return {
                "secop_1": pd.DataFrame(),
                "secop_2": pd.DataFrame(),
                "total_consorcios": 0,
                "truncado": False,
            }

        incluir_individual = alcance_busqueda in (ALCANCE_AMBOS, ALCANCE_INDIVIDUAL)
        incluir_consorcios = alcance_busqueda in (ALCANCE_AMBOS, ALCANCE_CONSORCIOS)

        # 1. Descubrir siempre los consorcios/UT del NIT para clasificar con precisión sin importar el alcance
        raw_grupos = self.client.buscar_grupos_integrante_secop2(nit_base)
        grupos = self._extraer_grupos_validos(raw_grupos, nit_base)

        codigos_consorcios = [g["codigo_grupo"] for g in grupos if g["codigo_grupo"]]
        nits_consorcios = [g["nit_grupo_base"] for g in grupos if g["nit_grupo_base"]]
        nombres_consorcios = [g["nombre_grupo"] for g in grupos if g["nombre_grupo"]]

        set_codigos_consorcios = set(codigos_consorcios)
        set_nits_consorcios = set(nits_consorcios)
        set_nombres_consorcios_norm = {normalizar_nombre_texto(n) for n in nombres_consorcios if n}

        mapa_grupos_por_codigo = {g["codigo_grupo"]: g for g in grupos if g["codigo_grupo"]}
        mapa_grupos_por_nit = {g["nit_grupo_base"]: g for g in grupos if g["nit_grupo_base"]}
        mapa_grupos_por_nombre = {
            normalizar_nombre_texto(g["nombre_grupo"]): g for g in grupos if g["nombre_grupo"]
        }

        # Consultar siempre nit_base permite detectar consorcios registrados bajo el NIT del integrante
        nits_consulta = [nit_base]
        if incluir_consorcios:
            nits_consulta.extend(nits_consorcios)

        # 2. Consulta en SECOP I
        registros_s1 = self.client.buscar_secop1_por_nit_y_consorcios(
            nit_base=nit_base,
            modo_estado=modo_estado,
            incluir_individual=True,
            nits_consorcios=nits_consorcios if incluir_consorcios else [],
            nombres_consorcios=nombres_consorcios if incluir_consorcios else [],
        )
        vistos_s1 = set()
        filas_s1 = []

        for r in registros_s1:
            estado = str(r.get("estado_del_proceso", "")).strip() or "Sin estado"
            num_proceso = str(r.get("numero_de_proceso", "")).strip() or "Sin número"
            contratista = str(r.get("nom_raz_social_contratista", "")).strip() or "Sin nombre"
            contratista_norm = normalizar_nombre_texto(contratista)
            entidad = str(r.get("nombre_de_la_entidad", "")).strip() or "Sin entidad"
            departamento = str(r.get("departamento_entidad", "")).strip() or "Sin departamento"
            doc_reg = str(r.get("documento_proveedor", "")).strip()
            doc_reg_base = limpiar_nit(doc_reg)["base"]

            meta_grupo_s1 = mapa_grupos_por_nombre.get(contratista_norm, {})
            nit_grupo_esp = meta_grupo_s1.get("nit_grupo_base", "")
            if (
                nit_grupo_esp
                and es_nit_consulta_valido(doc_reg_base)
                and doc_reg_base != nit_base
                and doc_reg_base != nit_grupo_esp
            ):
                continue

            es_cons_s1 = (
                doc_reg_base in set_nits_consorcios
                or contratista_norm in set_nombres_consorcios_norm
                or es_texto_consorcio(contratista)
            )
            es_directo = (doc_reg_base == nit_base) and not es_cons_s1

            if es_directo and not incluir_individual:
                continue
            if not es_directo and not incluir_consorcios:
                continue

            try:
                valor = float(r.get("valor_contrato") or 0)
            except (ValueError, TypeError):
                valor = 0.0

            llave = (estado, num_proceso, contratista_norm, doc_reg, valor)
            if llave in vistos_s1:
                continue
            vistos_s1.add(llave)

            vinculo = "NIT Directo" if es_directo else "Consorcio (Integrante)"

            filas_s1.append({
                "Vinculo": vinculo,
                "Estado_Contrato": estado,
                "Numero_Proceso": num_proceso,
                "NIT_Registrado": doc_reg or nit_base,
                "Contratista_o_Consorcio": contratista,
                "Entidad_Contratante": entidad,
                "Departamento": departamento,
                "Valor_Contrato": valor,
                "URL_Fuente": self._extraer_url(r.get("url_contrato")),
            })

        df_secop1 = pd.DataFrame(filas_s1)
        if not df_secop1.empty:
            df_secop1["_ord"] = df_secop1["Vinculo"].map({"NIT Directo": 0, "Consorcio (Integrante)": 1})
            df_secop1.sort_values(by=["_ord", "Valor_Contrato"], ascending=[True, False], inplace=True)
            df_secop1.drop(columns=["_ord"], inplace=True)

        # 3. Consulta en SECOP II (por NIT y codigo_proveedor / codigo_grupo exacto)
        provs_s2 = self.client.buscar_proveedores_secop2(nits_consulta)
        info_proveedores = {}
        info_proveedores_por_codigo = {}
        set_codigos_individuales = set()
        codigos_proveedores_s2 = []

        for p in provs_s2:
            nit_p = str(p.get("nit", "")).strip()
            base_p = limpiar_nit(nit_p)["base"]
            cod_p = str(p.get("codigo", "")).strip()
            if not base_p and not cod_p:
                continue
            nom_p = str(p.get("nombre", "")).strip()
            es_grupo_s2 = str(p.get("es_grupo", "")).strip().lower() in ("sí", "si", "true", "1")
            es_cons_p = (
                es_grupo_s2
                or (cod_p in set_codigos_consorcios)
                or (base_p in set_nits_consorcios)
                or es_texto_consorcio(nom_p)
            )
            meta = {
                "codigo": cod_p,
                "nit": nit_p,
                "nombre": nom_p,
                "es_consorcio": "Sí" if es_cons_p else "No",
                "rep_legal": str(p.get("nombre_representante_legal", "")).strip(),
            }
            if base_p:
                info_proveedores[base_p] = meta
            if cod_p:
                info_proveedores_por_codigo[cod_p] = meta
                if base_p == nit_base and not es_cons_p:
                    set_codigos_individuales.add(cod_p)
                if base_p == nit_base or incluir_consorcios:
                    codigos_proveedores_s2.append(cod_p)

        codigos_consulta = list(dict.fromkeys(
            codigos_proveedores_s2 + (codigos_consorcios if incluir_consorcios else [])
        ))

        contratos_s2 = self.client.buscar_contratos_secop2_por_nits_y_nombres(
            nits_base=nits_consulta,
            nombres_consorcios=[],
            modo_estado=MODO_TODOS,
            codigos_proveedores=codigos_consulta,
        )
        procesos_s2 = self.client.buscar_procesos_adjudicados_secop2_por_nits_y_nombres(
            nits_base=nits_consulta,
            nombres_consorcios=[],
            codigos_proveedores=codigos_consulta,
            modo_estado=modo_estado,
        )

        # Registrar todos los id_contrato existentes en jbjy-vk9h para evitar que procesos ya
        # contratados/terminados reaparezcan desde p6dx-8zbt al filtrar por otro estado
        ids_contratos_s2 = {
            str(c.get("id_contrato", "")).strip().upper()
            for c in contratos_s2
            if self._es_valor_valido(c.get("id_contrato", ""))
        }

        vistos_s2 = set()
        filas_s2 = []

        for c in contratos_s2:
            id_proceso = str(c.get("proceso_de_compra", "")).strip() or "Sin ID"
            id_contrato = str(c.get("id_contrato", "")).strip()
            estado = str(c.get("estado_contrato", "")).strip() or "Sin estado"
            if not self._contrato_s2_coincide_modo(estado, modo_estado):
                continue
            doc = str(c.get("documento_proveedor", "")).strip()
            base_doc = limpiar_nit(doc)["base"]
            cod_prov = str(c.get("codigo_proveedor", "")).strip()
            nombre_raw = str(c.get("proveedor_adjudicado", "")).strip()
            nombre_norm = normalizar_nombre_texto(nombre_raw)

            meta_prov = info_proveedores_por_codigo.get(cod_prov) or info_proveedores.get(base_doc, {})
            meta_grupo = (
                mapa_grupos_por_codigo.get(cod_prov)
                or mapa_grupos_por_nit.get(base_doc)
                or mapa_grupos_por_nombre.get(nombre_norm)
                or {}
            )

            nombre_prov = (
                nombre_raw
                or meta_prov.get("nombre", "")
                or meta_grupo.get("nombre_grupo", "")
                or "Sin nombre"
            )
            es_grupo_reg = str(c.get("es_grupo", "")).strip().lower() in ("sí", "si", "true", "1")
            es_cons = (
                es_grupo_reg
                or cod_prov in set_codigos_consorcios
                or base_doc in set_nits_consorcios
                or nombre_norm in set_nombres_consorcios_norm
                or meta_prov.get("es_consorcio") == "Sí"
                or es_texto_consorcio(nombre_prov)
            )
            es_directo = (base_doc == nit_base or cod_prov in set_codigos_individuales) and not es_cons

            if es_directo and not incluir_individual:
                continue
            if not es_directo and not incluir_consorcios:
                continue

            identificador_unico = id_contrato.upper() if self._es_valor_valido(id_contrato) else id_proceso.upper()
            llave = (identificador_unico, cod_prov or normalizar_nombre_texto(nombre_prov))
            if llave in vistos_s2:
                continue
            vistos_s2.add(llave)

            nit_mostrar = doc if self._es_valor_valido(doc) else (
                meta_prov.get("nit") or meta_grupo.get("nit_grupo_raw") or "No Definido (Consorcio)"
            )
            rep_legal = (
                meta_prov.get("rep_legal")
                or (str(c.get("nombre_representante_legal", "")).strip() if self._es_valor_valido(c.get("nombre_representante_legal", "")) else "")
            )
            vinculo = "NIT Directo" if es_directo else "Consorcio (Integrante)"

            filas_s2.append({
                "Vinculo": vinculo,
                "ID_Proceso": id_proceso,
                "Estado_Contrato": estado,
                "NIT": nit_mostrar,
                "Nombre_Proveedor": nombre_prov,
                "Es_Consorcio_Grupo": "Sí" if es_cons else "No",
                "Representante_Legal": rep_legal,
                "Entidad_Contratante": str(c.get("nombre_entidad", "")).strip(),
                "URL_Fuente": self._extraer_url(c.get("urlproceso")),
            })

        for pr in procesos_s2:
            if not self._proceso_s2_coincide_modo(pr, modo_estado):
                continue

            id_contrato_p = str(pr.get("id_contrato", "")).strip()
            if self._es_valor_valido(id_contrato_p) and id_contrato_p.upper() in ids_contratos_s2:
                continue

            id_proceso = str(pr.get("id_del_proceso", "")).strip() or "Sin ID"
            doc = str(pr.get("nit_del_proveedor_adjudicado", "")).strip()
            base_doc = limpiar_nit(doc)["base"]
            cod_prov = str(pr.get("codigoproveedor", "")).strip()
            nombre_raw = str(pr.get("nombre_del_proveedor", "")).strip()
            nombre_norm = normalizar_nombre_texto(nombre_raw)

            meta_prov = info_proveedores_por_codigo.get(cod_prov) or info_proveedores.get(base_doc, {})
            meta_grupo = (
                mapa_grupos_por_codigo.get(cod_prov)
                or mapa_grupos_por_nit.get(base_doc)
                or mapa_grupos_por_nombre.get(nombre_norm)
                or {}
            )

            nombre_prov = (
                (nombre_raw if self._es_valor_valido(nombre_raw) else "")
                or meta_prov.get("nombre", "")
                or meta_grupo.get("nombre_grupo", "")
                or "Consorcio / Proveedor Adjudicado"
            )
            llave = (id_proceso.upper(), cod_prov or normalizar_nombre_texto(nombre_prov))
            if llave in vistos_s2:
                continue

            es_cons = (
                cod_prov in set_codigos_consorcios
                or base_doc in set_nits_consorcios
                or nombre_norm in set_nombres_consorcios_norm
                or meta_prov.get("es_consorcio") == "Sí"
                or es_texto_consorcio(nombre_prov)
            )
            es_directo = (base_doc == nit_base or cod_prov in set_codigos_individuales) and not es_cons

            if es_directo and not incluir_individual:
                continue
            if not es_directo and not incluir_consorcios:
                continue

            vistos_s2.add(llave)
            estado_resumen = str(pr.get("estado_resumen", "")).strip()
            fase = str(pr.get("fase") or pr.get("estado_de_apertura_del_proceso") or "Adjudicado").strip()
            estado_mostrar = estado_resumen if self._es_valor_valido(estado_resumen) else fase

            nit_mostrar = doc if self._es_valor_valido(doc) else (
                meta_prov.get("nit") or meta_grupo.get("nit_grupo_raw") or "No Definido (Consorcio)"
            )
            vinculo = "NIT Directo" if es_directo else "Consorcio (Integrante)"

            filas_s2.append({
                "Vinculo": vinculo,
                "ID_Proceso": id_proceso,
                "Estado_Contrato": estado_mostrar,
                "NIT": nit_mostrar,
                "Nombre_Proveedor": nombre_prov,
                "Es_Consorcio_Grupo": "Sí" if es_cons else "No",
                "Representante_Legal": meta_prov.get("rep_legal", ""),
                "Entidad_Contratante": str(pr.get("entidad", "")).strip(),
                "URL_Fuente": self._extraer_url(pr.get("urlproceso")),
            })

        df_secop2 = pd.DataFrame(filas_s2)
        if not df_secop2.empty:
            df_secop2["_ord"] = df_secop2["Vinculo"].map({"NIT Directo": 0, "Consorcio (Integrante)": 1})
            df_secop2.sort_values(by=["_ord", "ID_Proceso"], ascending=[True, True], inplace=True)
            df_secop2.drop(columns=["_ord"], inplace=True)

        return {
            "secop_1": df_secop1,
            "secop_2": df_secop2,
            "total_consorcios": len(grupos),
            "truncado": self.client.hubo_truncamiento,
        }

    @staticmethod
    def exportar_excel(resultados: dict, ruta_salida: str = "resultados_secop.xlsx"):
        with pd.ExcelWriter(ruta_salida, engine="openpyxl") as writer:
            for hoja in ("secop_1", "secop_2"):
                df = resultados.get(hoja, pd.DataFrame())
                if df.empty:
                    pd.DataFrame({"Mensaje": ["Sin resultados para el NIT ingresado"]}).to_excel(
                        writer, sheet_name=hoja, index=False
                    )
                else:
                    df.to_excel(writer, sheet_name=hoja, index=False)