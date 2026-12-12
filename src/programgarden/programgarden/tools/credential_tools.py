
from typing import Optional, List, Dict, Any

_credentials: Dict[str, Dict[str, Any]] = {}


def list_credentials() -> List[Dict[str, Any]]:
    from programgarden_core import BrokerCredential

    result = []
    for cred_id, data in _credentials.items():
        cred = BrokerCredential(**data)
        result.append(cred.to_summary())

    return result


def create_credential(
    name: str,
    provider: str,
    app_key: str,
    app_secret: str,
    accounts: List[Dict[str, Any]],
) -> str:
    import uuid
    from datetime import datetime

    credential_id = f"cred-{uuid.uuid4().hex[:8]}"

    _credentials[credential_id] = {
        "credential_id": credential_id,
        "name": name,
        "provider": provider,
        "auth": {
            "app_key": f"***encrypted:{app_key[:4]}***",
            "app_secret": f"***encrypted:{app_secret[:4]}***",
        },
        "accounts": accounts,
        "created_at": datetime.utcnow().isoformat(),
        "is_valid": True,
    }

    return credential_id


def delete_credential(credential_id: str) -> bool:
    if credential_id in _credentials:
        del _credentials[credential_id]
        return True
    return False


def get_credential(credential_id: str) -> Optional[Dict[str, Any]]:
    return _credentials.get(credential_id)
