from ..backends.base import Backend
from .heroic import HeroicAmazonBackend, HeroicEpicBackend, HeroicGogBackend
from .lutris import LutrisGameBackend
from .lutris_epic import LutrisEpicBackend
from .steam import SteamGameBackend

# Ana paket listesine ZATEN dahil ediliyor (bkz. window.py:refresh() -
# `available_game_backends() + available_backends()`); yukarıdaki eski
# yorum yanlıştı - "backends"in ALL_BACKENDS'inden ayrı tutulmasının
# tek sebebi, oyun kaynaklarının disk haritası/sayımlarında ayrı
# gruplanması, ana listeden dışlanmaları DEĞİL.
GAME_BACKENDS: list[type[Backend]] = [
    SteamGameBackend,
    LutrisGameBackend,
    LutrisEpicBackend,
    HeroicEpicBackend,
    HeroicGogBackend,
    HeroicAmazonBackend,
]


def available_game_backends() -> list[Backend]:
    backends = []
    for cls in GAME_BACKENDS:
        backend = cls()
        if backend.is_available():
            backends.append(backend)
    return backends
