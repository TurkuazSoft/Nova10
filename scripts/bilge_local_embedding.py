# Dosya Yolu: REPO_ROOT/scripts/bilge_local_embedding.py
# Amac: BILGE modeline opsiyonel yerel embedding baglantisi
# Modul - Python Adapter
# Version: 0.1.0
# Aciklama: Sabit loopback vLLM API, model yukleme veya ag geri donusu yok
# Bagimli Oldugu Katman: Infrastructure

import http.client
import json
from dataclasses import dataclass

from bilge_retrieval import Embedding, EmbeddingIdentity, MODEL
from project_memory_hybrid import SemanticUnavailable

QUERY_PREFIX = 'Yönerge: Bir soru verildiğinde, soruyu yanıtlayan pasajları getirin\nSorgu: '
MAX_INPUT_BYTES = 32768
MAX_RESPONSE_BYTES = 131072
LOCAL_HOST = '127.0.0.1'
EMBEDDINGS_PATH = '/v1/embeddings'
RETRYABLE_STATUS = frozenset({429, 503})


@dataclass(frozen=True)
class LocalEmbeddingConfig:
    identity: EmbeddingIdentity
    port: int = 8000
    timeout_seconds: float = 10.0
    enabled: bool = False

    def __post_init__(self):
        if (not isinstance(self.identity, EmbeddingIdentity)
                or not self.identity.backend.startswith('vllm@')
                or type(self.port) is not int or not 1 <= self.port <= 65535
                or type(self.timeout_seconds) not in (int, float)
                or not 0.1 <= self.timeout_seconds <= 60
                or type(self.enabled) is not bool):
            raise ValueError('LOCAL_EMBEDDING_CONFIG_INVALID')


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('LOCAL_EMBEDDING_RESPONSE_INVALID')
        result[key] = value
    return result


def _reject_constant(_value):
    raise ValueError('LOCAL_EMBEDDING_RESPONSE_INVALID')


class LocalBilgeEmbedding:
    """Client for an externally admitted and configured local vLLM instance.

    The configured identity is not remotely attested by the HTTP response.
    """

    def __init__(self, config: LocalEmbeddingConfig):
        if not isinstance(config, LocalEmbeddingConfig):
            raise ValueError('LOCAL_EMBEDDING_CONFIG_INVALID')
        self._config = config

    def embed_query(self, text: str) -> Embedding:
        return self._embed(text, 'query')

    def embed_document(self, text: str) -> Embedding:
        return self._embed(text, 'document')

    # @dev-id NOVA10-MEM-LOCAL-010
    # @purpose Preserve role and model integrity across the local provider boundary.
    # @reason Only explicit availability failures may trigger lexical fallback.
    def _embed(self, text, role):
        if not self._config.enabled:
            raise SemanticUnavailable('LOCAL_EMBEDDING_DISABLED')
        if type(text) is not str or not text.strip() or len(text) > MAX_INPUT_BYTES:
            raise ValueError('LOCAL_EMBEDDING_INPUT_INVALID')
        try:
            prepared = (QUERY_PREFIX + text if role == 'query' else text).encode('utf-8')
        except UnicodeError:
            raise ValueError('LOCAL_EMBEDDING_INPUT_INVALID') from None
        if len(prepared) > MAX_INPUT_BYTES:
            raise ValueError('LOCAL_EMBEDDING_INPUT_INVALID')
        body = json.dumps({'model': MODEL, 'input': [prepared.decode('utf-8')],
                           'encoding_format': 'float'}, ensure_ascii=False).encode('utf-8')
        connection = http.client.HTTPConnection(
            LOCAL_HOST, self._config.port, timeout=self._config.timeout_seconds)
        try:
            connection.request('POST', EMBEDDINGS_PATH, body=body,
                               headers={'Content-Type': 'application/json',
                                        'Accept': 'application/json',
                                        'Connection': 'close'})
            response = connection.getresponse()
            if response.status in RETRYABLE_STATUS:
                raise SemanticUnavailable('LOCAL_EMBEDDING_UNAVAILABLE')
            if response.status != 200:
                raise ValueError('LOCAL_EMBEDDING_HTTP_INVALID')
            length = response.getheader('Content-Length')
            if length is not None:
                if not length.isascii() or not length.isdecimal() or len(length) > 6:
                    raise ValueError('LOCAL_EMBEDDING_RESPONSE_INVALID')
                if int(length) > MAX_RESPONSE_BYTES:
                    raise ValueError('LOCAL_EMBEDDING_RESPONSE_INVALID')
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES or (length is not None and len(raw) != int(length)):
                raise ValueError('LOCAL_EMBEDDING_RESPONSE_INVALID')
        except (ConnectionRefusedError, TimeoutError):
            raise SemanticUnavailable('LOCAL_EMBEDDING_UNAVAILABLE') from None
        except (OSError, http.client.HTTPException):
            raise ValueError('LOCAL_EMBEDDING_TRANSPORT_INVALID') from None
        finally:
            connection.close()
        try:
            result = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_object,
                                parse_constant=_reject_constant)
        except (ValueError, RecursionError):
            raise ValueError('LOCAL_EMBEDDING_RESPONSE_INVALID') from None
        if (type(result) is not dict or result.get('model') != MODEL
                or result.get('object') != 'list' or type(result.get('data')) is not list
                or len(result['data']) != 1):
            raise ValueError('LOCAL_EMBEDDING_RESPONSE_INVALID')
        item = result['data'][0]
        if (type(item) is not dict or item.get('object') != 'embedding'
                or type(item.get('index')) is not int or item['index'] != 0
                or type(item.get('embedding')) is not list):
            raise ValueError('LOCAL_EMBEDDING_RESPONSE_INVALID')
        return Embedding(self._config.identity, role, tuple(item['embedding']))
