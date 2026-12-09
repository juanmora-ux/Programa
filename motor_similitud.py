import pandas as pd
from rapidfuzz import fuzz
from normalizador import limpiar_nit, normalizar_nombre
from secop_client import SecopClient

class BuscadorSimilitudSecop:
    def __init__(self, umbral_similitud: float = 70.0):
        self.client = SecopClient()
        self.umbral = umbral_similitud

    @staticmethod
    def _extraer_url(valor_url) -> str:
        if isinstance(valor_url, dict):
            return str(valor_url.get("url", ""))
        return str(valor_url or "")

    def ejecutar_busqueda(
        self,
        nit_objetivo: str = "",
        nombre_objetivo: str = "",
        solo_adjudicado_celebrado: bool = True,
    ) -> dict[str, pd.DataFrame]:
        info_nit = limpiar_nit(nit_objetivo)
        nit_base = info_nit["base"]
        nombre_norm = normalizar_nombre(nombre_objetivo)
        tokens_nombre = nombre_norm.split()

        registros_crudos = []

        if nit_base:
            registros_crudos.extend(
                self.client.buscar_contratos_por_nit(
                    nit_base, solo_adjudicado_celebrado=solo_adjudicado_celebrado
                )
            )

        if tokens_nombre:
            registros_crudos.extend(
                self.client.buscar_contratos_por_palabras(
                    tokens_nombre, solo_adjudicado_celebrado=solo_adjudicado_celebrado
                )
            )

        vistos = set()
        filas_contratos = []

        for r in registros_crudos:
            estado = str(r.get("estado_del_proceso", "")).strip()
            estado_up = estado.upper()

            if solo_adjudicado_celebrado and not (
                "ADJUDICAD" in estado_up or "CELEBRAD" in estado_up
            ):
                continue

            doc = str(r.get("documento_proveedor", "")).strip()
            razon_social = str(r.get("nom_raz_social_contratista", "")).strip()
            num_proceso = str(r.get("numero_de_proceso", "")).strip()
            num_contrato = str(r.get("numero_del_contrato", "")).strip()
            identificador = num_contrato if num_contrato and num_contrato != "No Definido" else num_proceso
            modalidad = str(r.get("modalidad_de_contrataci_n", "")).strip()
            entidad = str(r.get("nombre_de_la_entidad", "")).strip()

            llave = (doc, razon_social, identificador, entidad, estado)
            if llave in vistos:
                continue
            vistos.add(llave)

            doc_limpio = limpiar_nit(doc)["base"]
            coincide_nit = bool(nit_base and doc_limpio == nit_base)

            if nombre_norm and razon_social:
                cand_norm = normalizar_nombre(razon_social)
                score = fuzz.token_set_ratio(nombre_norm, cand_norm)
            else:
                score = 100.0 if coincide_nit else 0.0

            if coincide_nit or score >= self.umbral:
                filas_contratos.append({
                    "Similitud_%": round(score, 1),
                    "Estado": estado or "Sin estado",
                    "Proceso_Contrato": identificador,
                    "Modalidad": modalidad,
                    "NIT_Registrado": doc,
                    "Contratista_o_Consorcio": razon_social,
                    "Es_Consorcio_o_UT": any(
                        p in razon_social.upper() for p in ("CONSORCIO", "UNION TEMPORAL", "U.T.")
                    ),
                    "Entidad_Contratante": entidad,
                    "Objeto": str(r.get("objeto_a_contratar") or r.get("objeto_del_proceso") or "")[:250],
                    "Valor_Contrato": float(r.get("valor_contrato") or 0),
                    "Fecha_Firma": str(r.get("fecha_de_firma_del_contrato", ""))[:10],
                    "Fuente": r.get("origen", "SECOP"),
                    "URL": self._extraer_url(r.get("url_contrato")),
                })

        df_contratos = pd.DataFrame(filas_contratos)
        if not df_contratos.empty:
            df_contratos.sort_values(
                by=["Similitud_%", "Valor_Contrato"], ascending=[False, False], inplace=True
            )

        palabra_principal = max(tokens_nombre, key=len) if tokens_nombre else ""
        provs_s2 = self.client.buscar_proveedores_secop2(nit_base=nit_base, nombre=palabra_principal)
        filas_proveedores = []
        for p in provs_s2:
            nom_p = str(p.get("nombre", ""))
            score_p = fuzz.token_set_ratio(nombre_norm, normalizar_nombre(nom_p)) if nombre_norm else 100.0
            if (nit_base and limpiar_nit(p.get("nit", ""))["base"] == nit_base) or score_p >= self.umbral:
                filas_proveedores.append({
                    "Similitud_%": round(score_p, 1),
                    "NIT": p.get("nit", ""),
                    "Nombre_Proveedor": nom_p,
                    "Es_Consorcio_Grupo": p.get("es_grupo", "No"),
                    "Representante_Legal": p.get("nombre_representante_legal", ""),
                    "ID_Rep_Legal": p.get("identificacion_representante_legal", ""),
                    "Departamento": p.get("departamento", ""),
                    "Municipio": p.get("municipio", ""),
                })

        df_proveedores = pd.DataFrame(filas_proveedores)
        if not df_proveedores.empty:
            df_proveedores.drop_duplicates(subset=["NIT", "Nombre_Proveedor"], inplace=True)
            df_proveedores.sort_values(by="Similitud_%", ascending=False, inplace=True)

        return {"contratos": df_contratos, "proveedores_s2": df_proveedores}

    @staticmethod
    def exportar_excel(resultados: dict[str, pd.DataFrame], ruta_salida: str = "resultados_secop.xlsx"):
        with pd.ExcelWriter(ruta_salida, engine="openpyxl") as writer:
            for hoja, df in resultados.items():
                if df.empty:
                    pd.DataFrame({"Mensaje": ["Sin resultados para los criterios ingresados"]}).to_excel(
                        writer, sheet_name=hoja, index=False
                    )
                else:
                    df.to_excel(writer, sheet_name=hoja, index=False)