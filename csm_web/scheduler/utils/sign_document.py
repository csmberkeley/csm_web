import datetime
import os
from functools import lru_cache
from urllib.parse import quote

from botocore.signers import CloudFrontSigner
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from django.utils import timezone

from csm_web import settings

key_id = os.getenv("SIGN_KEY_ID")
private_key_file = os.path.join(settings.BASE_DIR, "private_key.pem")
CLOUDFRONT_DOMAIN = "dysweoslr1ko6.cloudfront.net"
LINK_LIFETIME = datetime.timedelta(hours=1)


@lru_cache(maxsize=1)
def _private_key():
    with open(private_key_file, "rb") as key_file:
        return serialization.load_pem_private_key(key_file.read(), password=None)


def _rsa_sign(message: bytes) -> bytes:
    # CloudFront signed URLs require RSA with SHA-1
    return _private_key().sign(message, padding.PKCS1v15(), hashes.SHA1())


def sign_document(url, start_time, end_time):
    """Signed CloudFront URL valid until end_time (and not before start_time, if given)."""
    signer = CloudFrontSigner(key_id, _rsa_sign)
    policy = signer.build_policy(
        url, date_less_than=end_time, date_greater_than=start_time
    )
    return signer.generate_presigned_url(url, policy=policy)


def signed_worksheet_file_url(file_field, worksheet, is_coordinator=False):
    """Signed link for one of a worksheet's files, or None if there is no file
    or students shouldn't have access right now."""
    if not file_field:
        return None
    now = timezone.now()
    expires = now + LINK_LIFETIME
    if not is_coordinator:
        if worksheet.start_time and worksheet.start_time > now:
            return None  # not released yet
        if worksheet.end_time:
            if worksheet.end_time <= now:
                return None  # already ended
            expires = min(expires, worksheet.end_time)  # link dies at the end time
    url = f"https://{CLOUDFRONT_DOMAIN}/{quote(file_field.name)}"
    return sign_document(url, None, expires)
