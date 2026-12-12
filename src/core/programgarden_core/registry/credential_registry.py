
from typing import Dict, List, Optional, Any
import json
import os
from pathlib import Path
from datetime import datetime
import uuid

from programgarden_core.models.credential import (
    Credential,
    CredentialTypeSchema,
    BUILTIN_CREDENTIAL_SCHEMAS,
)


class CredentialTypeRegistry:
    
    def __init__(self):
        self._schemas: Dict[str, CredentialTypeSchema] = {}
        for type_id, schema in BUILTIN_CREDENTIAL_SCHEMAS.items():
            self._schemas[type_id] = schema
    
    def register(self, schema: CredentialTypeSchema) -> None:
        self._schemas[schema.type_id] = schema
    
    def get(self, type_id: str) -> Optional[CredentialTypeSchema]:
        return self._schemas.get(type_id)
    
    def list_types(self) -> List[CredentialTypeSchema]:
        return list(self._schemas.values())
    
    def get_type_ids(self) -> List[str]:
        return list(self._schemas.keys())
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            type_id: schema.model_dump()
            for type_id, schema in self._schemas.items()
        }


class CredentialStore:
    
    def create(self, credential: Credential) -> Credential:
        raise NotImplementedError
    
    def get(self, credential_id: str) -> Optional[Credential]:
        raise NotImplementedError
    
    def list(self, user_id: str = "default", credential_type: Optional[str] = None) -> List[Credential]:
        raise NotImplementedError
    
    def update(self, credential_id: str, updates: Dict[str, Any]) -> Optional[Credential]:
        raise NotImplementedError
    
    def delete(self, credential_id: str) -> bool:
        raise NotImplementedError


class MemoryCredentialStore(CredentialStore):
    
    def __init__(self):
        self._credentials: Dict[str, Credential] = {}
    
    def create(self, credential: Credential) -> Credential:
        if not credential.credential_id:
            credential.credential_id = str(uuid.uuid4())
        credential.created_at = datetime.utcnow()
        credential.updated_at = datetime.utcnow()
        self._credentials[credential.credential_id] = credential
        return credential

    def get(self, credential_id: str) -> Optional[Credential]:
        return self._credentials.get(credential_id)

    def list(self, user_id: str = "default", credential_type: Optional[str] = None) -> List[Credential]:
        results = []
        for cred in self._credentials.values():
            if cred.user_id != user_id:
                continue
            if credential_type and cred.credential_type != credential_type:
                continue
            results.append(cred)
        return results

    def update(self, credential_id: str, updates: Dict[str, Any]) -> Optional[Credential]:
        cred = self._credentials.get(credential_id)
        if not cred:
            return None

        for key, value in updates.items():
            if hasattr(cred, key):
                setattr(cred, key, value)
        cred.updated_at = datetime.utcnow()
        return cred

    def delete(self, credential_id: str) -> bool:
        if credential_id in self._credentials:
            del self._credentials[credential_id]
            return True
        return False


class JsonFileCredentialStore(CredentialStore):

    def __init__(self, file_path: str = "credentials.json"):
        self._file_path = Path(file_path)
        self._credentials: Dict[str, Credential] = {}
        self._load()

    def _load(self):
        if self._file_path.exists():
            try:
                with open(self._file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    for cred_dict in data.get("credentials", []):
                        cred = Credential(**cred_dict)
                        self._credentials[cred.credential_id] = cred
                print(f"📂 Loaded {len(self._credentials)} credentials from {self._file_path}")
            except Exception as e:
                print(f"Warning: Failed to load credentials from {self._file_path}: {e}")

    def _save(self):
        data = {
            "credentials": [
                cred.model_dump(mode='json')
                for cred in self._credentials.values()
            ]
        }
        with open(self._file_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def create(self, credential: Credential) -> Credential:
        if not credential.credential_id:
            credential.credential_id = str(uuid.uuid4())
        credential.created_at = datetime.utcnow()
        credential.updated_at = datetime.utcnow()
        self._credentials[credential.credential_id] = credential
        self._save()
        return credential
    
    def get(self, credential_id: str) -> Optional[Credential]:
        return self._credentials.get(credential_id)
    
    def list(self, user_id: str = "default", credential_type: Optional[str] = None) -> List[Credential]:
        results = []
        for cred in self._credentials.values():
            if cred.user_id != user_id:
                continue
            if credential_type and cred.credential_type != credential_type:
                continue
            results.append(cred)
        return results
    
    def update(self, credential_id: str, updates: Dict[str, Any]) -> Optional[Credential]:
        cred = self._credentials.get(credential_id)
        if not cred:
            return None
        
        for key, value in updates.items():
            if hasattr(cred, key):
                setattr(cred, key, value)
        cred.updated_at = datetime.utcnow()
        self._save()
        return cred
    
    def delete(self, credential_id: str) -> bool:
        if credential_id in self._credentials:
            del self._credentials[credential_id]
            self._save()
            return True
        return False


_credential_type_registry: Optional[CredentialTypeRegistry] = None
_credential_store: Optional[CredentialStore] = None


def get_credential_type_registry() -> CredentialTypeRegistry:
    global _credential_type_registry
    if _credential_type_registry is None:
        _credential_type_registry = CredentialTypeRegistry()
    return _credential_type_registry


def get_credential_store() -> CredentialStore:
    global _credential_store
    if _credential_store is None:
        store_path = os.environ.get("PROGRAMGARDEN_CREDENTIAL_STORE")
        if store_path:
            _credential_store = JsonFileCredentialStore(store_path)
        else:
            _credential_store = MemoryCredentialStore()
    return _credential_store


def set_credential_store(store: CredentialStore):
    global _credential_store
    _credential_store = store
