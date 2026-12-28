"""Read application-specific secrets from the Windows credential store."""
import os


def credential(provider):
    if os.name != "nt":
        return None
    import win32cred
    import pywintypes
    try:
        item = win32cred.CredRead("EndoResearch/" + provider, win32cred.CRED_TYPE_GENERIC)
        return item["CredentialBlob"].decode("utf-16-le")
    except (pywintypes.error, UnicodeError):
        return None
