import re
import unicodedata

STOPWORDS_CONTRATACION = {
    "CONSORCIO", "UNION", "TEMPORAL", "UT", "U", "T",
    "SAS", "S", "A", "SA", "LTDA", "LIMITADA", "SOCIEDAD",
    "ANONIMA", "COMANDITA", "COLECTIVA", "EMPRESA", "UNIPERSONAL",
    "EU", "INC", "CORP", "CIA", "COMPANIA", "DE", "DEL", "LA", "LAS",
    "EL", "LOS", "Y", "E", "EN", "PARA", "POR", "CON", "AL"
}

def quitar_tildes(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in nfkd if not unicodedata.combining(c))

def calcular_dv_dian(nit_base: str) -> str:
    """Calcula el dígito de verificación (Módulo 11 DIAN) para un NIT sin DV."""
    digitos = re.sub(r"\D", "", str(nit_base))
    if not digitos:
        return ""
    factores = [3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71]
    suma = sum(int(d) * factores[i] for i, d in enumerate(reversed(digitos)))
    residuo = suma % 11
    return str(residuo if residuo in (0, 1) else 11 - residuo)

def limpiar_nit(nit: str) -> dict:
    """
    Extrae el NIT base (sin DV) y valida si el input incluía dígito de verificación.
    Ej: '900.123.456-1' -> {'base': '900123456', 'dv_calculado': '8', 'completo': '900123456-8'}
    """
    raw = str(nit).strip()
    if "-" in raw:
        parte_base = raw.split("-")[0]
    else:
        solo_num = re.sub(r"\D", "", raw)
        # En Colombia los NIT de personas jurídicas suelen tener 9 dígitos + 1 DV (10 total)
        parte_base = solo_num[:9] if len(solo_num) == 10 and solo_num.startswith(("8", "9")) else solo_num

    base = re.sub(r"\D", "", parte_base)
    dv = calcular_dv_dian(base) if base else ""
    return {
        "base": base,
        "dv_calculado": dv,
        "completo": f"{base}-{dv}" if base else ""
    }

def normalizar_nombre(nombre: str) -> str:
    """Convierte a mayúsculas, quita tildes/signos y filtra siglas societarias."""
    if not nombre:
        return ""
    limpio = quitar_tildes(str(nombre)).upper()
    limpio = re.sub(r"[^A-Z0-9\s]", " ", limpio)
    tokens = [t for t in limpio.split() if t not in STOPWORDS_CONTRATACION and len(t) > 1]
    return " ".join(tokens)