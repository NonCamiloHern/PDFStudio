"""Firmas criptográficas PAdES con pyHanko (MIT): firmar con PKCS#12 y validar.

Sin Qt. La firma se añade como actualización incremental sobre los bytes de un PDF
ya guardado; cualquier edición posterior debe guardarse también de forma incremental
o invalidará la firma (la validación lo detecta)."""
from __future__ import annotations

import datetime as _dt
import io
import logging
import os
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", message=".*DSA is deprecated.*")
warnings.filterwarnings("ignore", category=DeprecationWarning, module="pyhanko.*")
logging.getLogger("pyhanko").setLevel(logging.CRITICAL)
logging.getLogger("pyhanko_certvalidator").setLevel(logging.CRITICAL)


def available() -> bool:
    try:
        import pyhanko.sign  # noqa: F401
        return True
    except Exception:
        return False


def create_self_signed(out: str, name: str, password: str, email: str = "", org: str = "", days: int = 1095):
    """Crea un certificado autofirmado (RSA 3072, firma digital + no repudio) en un archivo PKCS#12."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    attrs = [x509.NameAttribute(NameOID.COMMON_NAME, name)]
    if org:
        attrs.append(x509.NameAttribute(NameOID.ORGANIZATION_NAME, org))
    if email:
        attrs.append(x509.NameAttribute(NameOID.EMAIL_ADDRESS, email))
    subject = x509.Name(attrs)
    now = _dt.datetime.now(_dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - _dt.timedelta(minutes=5))
            .not_valid_after(now + _dt.timedelta(days=days))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=True, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                         crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.EMAIL_PROTECTION]), critical=False)
            .sign(key, hashes.SHA256()))
    enc = (serialization.BestAvailableEncryption(password.encode()) if password
           else serialization.NoEncryption())
    data = pkcs12.serialize_key_and_certificates(name.encode(), key, cert, None, enc)
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    return out


def certificate_info(p12: str, password: str) -> dict:
    """Datos del certificado de un PKCS#12 (lanza ValueError si la contraseña es incorrecta)."""
    from cryptography.hazmat.primitives.serialization import pkcs12
    try:
        key, cert, _extra = pkcs12.load_key_and_certificates(Path(p12).read_bytes(),
                                                             password.encode() if password else None)
    except Exception as e:
        raise ValueError("No se pudo abrir el certificado: contraseña incorrecta o archivo dañado") from e
    if key is None or cert is None:
        raise ValueError("El archivo PKCS#12 no contiene clave privada y certificado")
    now = _dt.datetime.now(_dt.timezone.utc)
    from cryptography import x509 as cx509
    try:
        ku = cert.extensions.get_extension_for_class(cx509.KeyUsage).value
        can_sign = bool(ku.digital_signature or ku.content_commitment)
    except cx509.ExtensionNotFound:
        can_sign = True
    return {"subject": cert.subject.rfc4514_string(), "issuer": cert.issuer.rfc4514_string(),
            "not_before": cert.not_valid_before_utc.isoformat(),
            "not_after": cert.not_valid_after_utc.isoformat(), "self_signed": cert.subject == cert.issuer,
            "name": _cn(cert.subject), "expired": now > cert.not_valid_after_utc,
            "not_yet_valid": now < cert.not_valid_before_utc, "can_sign": can_sign}


def check_signing_certificate(p12: str, password: str) -> dict:
    """Valida el certificado propio antes de firmar: vigencia y uso de clave."""
    info = certificate_info(p12, password)
    if info["expired"]:
        raise ValueError(f"El certificado caducó el {info['not_after'][:10]}")
    if info["not_yet_valid"]:
        raise ValueError(f"El certificado no es válido hasta el {info['not_before'][:10]}")
    if not info["can_sign"]:
        raise ValueError("El certificado no permite firmar (uso de clave sin «firma digital»)")
    return info


def make_timestamper(tsa_url: str, timeout: int = 15):
    """Cliente RFC 3161 por HTTP(S). Solo se envía el resumen (hash) de la firma, no el documento."""
    from pyhanko.sign.timestamps import HTTPTimeStamper
    if not tsa_url.lower().startswith(("http://", "https://")):
        raise ValueError("La dirección del servidor de sellado debe empezar por http:// o https://")
    return HTTPTimeStamper(tsa_url, timeout=timeout)


def export_certificate(p12: str, password: str, out: str) -> str:
    """Exporta el certificado público (PEM) para que otros lo marquen como de confianza."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.serialization import pkcs12
    _k, cert, _e = pkcs12.load_key_and_certificates(Path(p12).read_bytes(), password.encode() if password else None)
    Path(out).write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return out


def _cn(name):
    from cryptography.x509.oid import NameOID
    v = name.get_attributes_for_oid(NameOID.COMMON_NAME)
    return v[0].value if v else name.rfc4514_string()


def signature_fields(data: bytes) -> list[dict]:
    """Campos de firma del PDF: [{name, signed, page, rect}]."""
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.fields import enumerate_sig_fields
    r = PdfFileReader(io.BytesIO(data), strict=False)
    out = []
    for name, value, ref in enumerate_sig_fields(r):
        out.append({"name": name, "signed": value is not None})
    return out


def sign_bytes(data: bytes, p12: str, password: str, *, field: str | None = None, page: int = 0,
               rect: tuple | None = None, reason: str = "", location: str = "", contact: str = "",
               visible_text: bool = True, certify: bool = False, tsa_url: str = "",
               timestamper=None) -> bytes:
    """Firma (PAdES B-B, o B-T con sello de tiempo RFC 3161 si se indica `tsa_url` o
    `timestamper`; SHA-256) y devuelve el PDF firmado.

    field: nombre de un campo de firma existente o nuevo. rect: (x0, y0, x1, y1) en coordenadas
    PyMuPDF (origen arriba-izquierda) de la página `page` para una firma visible; None = invisible
    (salvo que el campo ya exista con su propio rectángulo)."""
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import fields, signers
    from pyhanko.stamp import TextStampStyle
    from pyhanko.pdf_utils.text import TextBoxStyle
    from pyhanko.sign.fields import MDPPerm

    check_signing_certificate(p12, password)
    if timestamper is None and tsa_url:
        timestamper = make_timestamper(tsa_url)
    signer = signers.SimpleSigner.load_pkcs12(p12, passphrase=password.encode() if password else None)
    if signer is None:
        raise ValueError("No se pudo abrir el certificado: contraseña incorrecta o archivo dañado")
    w = IncrementalPdfFileWriter(io.BytesIO(data), strict=False)
    existing = {f["name"]: f for f in signature_fields(data)}
    if field and existing.get(field, {}).get("signed"):
        raise ValueError(f"El campo «{field}» ya está firmado")
    if not field:
        n = 1
        while f"Firma{n}" in existing:
            n += 1
        field = f"Firma{n}"
    spec = None
    if field not in existing:
        box = None
        if rect is not None:
            # pyHanko usa coordenadas PDF (origen abajo-izquierda, espacio sin rotar del mediabox)
            import pymupdf
            with pymupdf.open(stream=data, filetype="pdf") as d:
                pg = d[page]
                r = pymupdf.Rect(rect) * pg.transformation_matrix  # a coordenadas PDF
                # transformation_matrix incluye el cropbox; el mediabox puede tener origen distinto
                mb = pg.mediabox
                r = pymupdf.Rect(r.x0 + mb.x0, r.y0 + mb.y0, r.x1 + mb.x0, r.y1 + mb.y0)
            box = (int(r.x0), int(r.y0), int(r.x1), int(r.y1))
        spec = fields.SigFieldSpec(sig_field_name=field, on_page=page, box=box)
    meta = signers.PdfSignatureMetadata(
        field_name=field, reason=reason or None, location=location or None, contact_info=contact or None,
        md_algorithm="sha256", subfilter=fields.SigSeedSubFilter.PADES,
        certify=certify, docmdp_permissions=MDPPerm.FILL_FORMS if certify else MDPPerm.FILL_FORMS)
    style = TextStampStyle(
        stamp_text=("Firmado digitalmente por %(signer)s\nFecha: %(ts)s" +
                    ("\nMotivo: " + reason.replace("%", "%%") if reason else "")) if visible_text else " ",
        text_box_style=TextBoxStyle(font_size=8), border_width=1, background=None,
        timestamp_format="%Y-%m-%d %H:%M:%S %Z")
    pdf_signer = signers.PdfSigner(meta, signer=signer, stamp_style=style, new_field_spec=spec,
                                   timestamper=timestamper)
    out = io.BytesIO()
    try:
        pdf_signer.sign_pdf(w, output=out)
    except Exception as e:
        if timestamper is not None and "timestamp" in type(e).__name__.lower() + str(e).lower():
            raise ValueError(f"El servidor de sellado de tiempo no respondió correctamente: {e}") from e
        raise
    return out.getvalue()


def sign_file(src: str, out: str, p12: str, password: str, **kw) -> dict:
    data = Path(src).read_bytes()
    signed = sign_bytes(data, p12, password, **kw)
    tmp = out + ".tmp"
    with open(tmp, "wb") as f:
        f.write(signed)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, out)
    return {"out": out}


_SYSTEM_ROOTS = None


def system_roots():
    """Autoridades de confianza del sistema (paquete ca-certificates)."""
    global _SYSTEM_ROOTS
    if _SYSTEM_ROOTS is None:
        import ssl
        from asn1crypto import pem, x509 as ax509
        roots = []
        paths = [ssl.get_default_verify_paths().cafile, "/etc/pki/tls/certs/ca-bundle.crt",
                 "/etc/ssl/certs/ca-certificates.crt"]
        for p in paths:
            if p and os.path.exists(p):
                for _t, _h, der in pem.unarmor(Path(p).read_bytes(), multiple=True):
                    try:
                        roots.append(ax509.Certificate.load(der))
                    except Exception:
                        pass
                break
        _SYSTEM_ROOTS = roots
    return _SYSTEM_ROOTS


def _trust_context(extra_trust: list[str] | None, online: bool = False):
    from pyhanko.keys import load_cert_from_pemder
    from pyhanko_certvalidator import ValidationContext
    roots = list(system_roots())
    for p in extra_trust or []:
        try:
            roots.append(load_cert_from_pemder(p))
        except Exception:
            pass
    # Sin conexión: cadena, vigencia y uso de clave. En línea: además OCSP/CRL ("soft-fail": si el
    # servidor de revocación no responde no se marca como revocado, pero se indica en el informe).
    return ValidationContext(trust_roots=roots, allow_fetching=online,
                             revocation_mode="soft-fail")


MODIFICATION_TEXT = {
    "NONE": "Sin cambios posteriores",
    "LTA_UPDATES": "Solo datos de validación a largo plazo",
    "FORM_FILLING": "Solo relleno de formularios",
    "ANNOTATIONS": "Solo anotaciones",
    "OTHER": "Modificado después de firmar",
}


def verify_bytes(data: bytes, trust: list[str] | None = None, online: bool = False) -> list[dict]:
    """Valida todas las firmas. Devuelve por firma: campo, firmante, fecha, intact (hash correcto),
    valid (firma criptográfica correcta), trusted (cadena de confianza), covers_all, modification,
    summary (texto en español) y ok (íntegra, válida y sin cambios no permitidos)."""
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.validation import validate_pdf_signature
    r = PdfFileReader(io.BytesIO(data), strict=False)
    res = []
    for emb in r.embedded_signatures:
        item = {"field": emb.field_name, "signer": "", "time": None, "intact": False, "valid": False,
                "trusted": False, "covers_all": False, "modification": "", "reason": "", "error": None}
        try:
            cert = emb.signer_cert
            item["signer"] = cert.subject.native.get("common_name") or cert.subject.human_friendly
            item["self_signed"] = cert.self_signed in ("yes", "maybe")
            sd = emb.sig_object
            item["reason"] = str(sd.get("/Reason", "")) if "/Reason" in sd else ""
            st = validate_pdf_signature(emb, _trust_context(trust, online),
                                        ts_validation_context=_trust_context(trust, online))
            item.update(intact=bool(st.intact), valid=bool(st.valid), trusted=bool(st.trusted))
            now = _dt.datetime.now(_dt.timezone.utc)
            item["cert_not_after"] = cert["tbs_certificate"]["validity"]["not_after"].native.isoformat()
            item["cert_expired"] = cert["tbs_certificate"]["validity"]["not_after"].native < now
            item["issuer"] = cert.issuer.native.get("common_name") or cert.issuer.human_friendly
            rev = getattr(st, "revocation_details", None)
            item["revoked"] = rev is not None
            if rev is not None:
                item["revoked_at"] = rev.revocation_date.isoformat()
            item["online"] = online
            ts = getattr(st, "timestamp_validity", None)
            if ts is not None:
                item["timestamp"] = {"time": ts.timestamp.isoformat(), "intact": bool(ts.intact),
                                     "valid": bool(ts.valid), "trusted": bool(ts.trusted),
                                     "tsa": (ts.signing_cert.subject.native.get("common_name")
                                             if ts.signing_cert is not None else "")}
                item["time"] = ts.timestamp.isoformat()
            if st.signer_reported_dt:
                item["time"] = st.signer_reported_dt.isoformat()
            cov = getattr(st, "coverage", None)
            item["covers_all"] = cov is not None and cov.name == "ENTIRE_FILE"
            lvl = getattr(st, "modification_level", None)
            item["modification"] = lvl.name if lvl is not None else ("NONE" if item["covers_all"] else "OTHER")
            docmdp = getattr(st, "docmdp_ok", True)
            item["ok"] = (item["intact"] and item["valid"] and docmdp is not False
                          and item["modification"] != "OTHER" and not item["revoked"]
                          and (not item.get("timestamp") or (item["timestamp"]["intact"] and item["timestamp"]["valid"])))
        except Exception as e:
            item["error"] = str(e)
            item["ok"] = False
        item["summary"] = _summary(item)
        res.append(item)
    return res


def _summary(it):
    if it.get("error"):
        return f"No se pudo validar: {it['error']}"
    if not (it["intact"] and it["valid"]):
        return "FIRMA NO VÁLIDA: el documento fue alterado o la firma está dañada"
    if it.get("revoked"):
        return f"CERTIFICADO REVOCADO ({it.get('revoked_at', '')[:10]}): la firma no es fiable"
    parts = ["Firma íntegra y criptográficamente válida"]
    parts.append(MODIFICATION_TEXT.get(it["modification"], it["modification"]))
    ts = it.get("timestamp")
    if ts:
        parts.append(("sello de tiempo válido" if ts["intact"] and ts["valid"] else "SELLO DE TIEMPO NO VÁLIDO") +
                     f" ({ts['time'][:19].replace('T', ' ')}" + (", TSA de confianza)" if ts["trusted"] else
                                                                 ", TSA no verificada)"))
    else:
        parts.append("sin sello de tiempo (la fecha la declara el firmante)")
    if it.get("cert_expired"):
        parts.append("el certificado ha caducado" + (" (la firma es anterior, según el sello)" if ts else ""))
    parts.append("certificado de confianza" if it["trusted"] else
                 ("certificado autofirmado (no de confianza)" if it.get("self_signed")
                  else "certificado no verificado contra una autoridad de confianza"))
    return "; ".join(parts)


def verify_file(path: str, trust: list[str] | None = None, online: bool = False) -> list[dict]:
    return verify_bytes(Path(path).read_bytes(), trust, online)
