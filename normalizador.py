import re
import unicodedata

PALABRAS_CONSORCIO = (
    "CONSORCIO",
    "UNION TEMPORAL",
    "UNIÓN TEMPORAL",
    "U.T.",
    "U.T ",
    "UT ",
    "PROPONENTE PLURAL",
    "PROMESA DE SOCIEDAD",
)

PESOS_DIAN = [3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71]


def calcular_dv_dian(nit_base: str) -> str:
    """Calcula el dígito de verificación DIAN usando hasta los últimos 15 dígitos."""
    digitos = "".join(c for c in str(nit_base) if c.isdigit())
    if not digitos:
        return ""

    # Tomar máximo 15 dígitos desde la derecha evita IndexError en PESOS_DIAN
    digitos_acotados = digitos[-len(PESOS_DIAN) :]
    suma = 0
    for i, caracter in enumerate(reversed(digitos_acotados)):
        suma += int(caracter) * PESOS_DIAN[i]

    residuo = suma % 11
    if residuo in (0, 1):
        return str(residuo)
    return str(11 - residuo)


def limpiar_nit(nit_raw: str) -> dict[str, str]:
    """Normaliza un NIT colombiano tolerando puntos, guiones, espacios o celdas múltiples."""
    texto = str(nit_raw or "").strip()
    if not texto:
        return {
            "original": "",
            "base": "",
            "dv_ingresado": "",
            "dv_calculado": "",
            "nit_completo": "",
        }

    # Si SECOP trae varios documentos separados por /, ; o coma, tomar el primero
    primer_bloque = re.split(r"[/;,]", texto)[0].strip()

    dv_ingresado = ""
    if "-" in primer_bloque:
        partes = primer_bloque.split("-", 1)
        parte_base = partes[0]
        digitos_dv = "".join(c for c in partes[1] if c.isdigit())
        dv_ingresado = digitos_dv[:1]
    else:
        parte_base = primer_bloque

    base = "".join(c for c in parte_base if c.isdigit())
    if not base:
        return {
            "original": texto,
            "base": "",
            "dv_ingresado": "",
            "dv_calculado": "",
            "nit_completo": "",
        }

    dv_calculado = calcular_dv_dian(base)
    dv_final = dv_ingresado or dv_calculado

    return {
        "original": texto,
        "base": base,
        "dv_ingresado": dv_ingresado,
        "dv_calculado": dv_calculado,
        "nit_completo": f"{base}-{dv_final}" if dv_final else base,
    }


def es_texto_consorcio(texto: str) -> bool:
    """Detecta si una razón social corresponde a un consorcio o unión temporal."""
    nombre_up = f" {str(texto or '').strip().upper()} "
    return any(palabra in nombre_up for palabra in PALABRAS_CONSORCIO)


def es_nit_consulta_valido(nit_raw: str) -> bool:
    """Valida que un NIT/documento sea real para consulta y descarta valores comodín como '000000000'."""
    digitos = limpiar_nit(nit_raw)["base"]
    if len(digitos) < 5:
        return False
    if int(digitos) == 0:
        return False
    if len(set(digitos)) <= 1:
        return False
    if digitos in ("12345678", "123456789", "1234567890", "0123456789"):
        return False
    return True


def normalizar_nombre_texto(texto: str) -> str:
    """Normaliza razón social en mayúsculas sin tildes ni espacios redundantes para comparación."""
    bruto = str(texto or "").strip().upper()
    if not bruto:
        return ""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFKD", bruto) if not unicodedata.combining(c)
    )
    return " ".join(sin_tildes.split())