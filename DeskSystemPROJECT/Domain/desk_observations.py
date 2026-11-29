"""Configured desk reads and observation storage shared by movement and review."""
from ..Data import desk_api_client, desk_repository


class DeskObservations:
    def __init__(self, base_url, api_key, api=desk_api_client, readings=desk_repository):
        self._url, self._key = base_url, api_key
        self._api, self._readings = api, readings

    def validate(self):
        self._api.validate_config(self._url, self._key)

    def read(self, desk_id, timeout=5):
        return self._api.get_desk(self._url, self._key, desk_id, timeout=timeout)

    def save(self, record):
        return self._readings.save_desk(record)
