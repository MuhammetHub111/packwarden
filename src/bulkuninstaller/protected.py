"""Kritik sistem paketleri koruması — geriye dönük uyumluluk katmanı.

Gerçek sınıflandırma mantığı (sabit liste + önek + required_by eşiği,
ileride dağıtım ailesi/özel katmanlar ve native sağlayıcılar)
`criticality.py`'de yaşıyor. Bu dosya yalnızca iki şeyi koruyor:

- `_unqualified_name()`: `orphans.py` hâlâ bunu doğrudan buradan
  import ediyor (bkz. orphans.py:17) — `criticality`'den buraya
  re-export ediliyor, çağıranların hiçbiri değişmek zorunda değil.
- `is_protected(pkg)`: eski True/False sözleşmesi birebir korunuyor —
  yalnızca `Tier.CRITICAL` için True (bkz. criticality.classify()).
"""

from .backends.base import Package
from .criticality import Tier, _unqualified_name, classify

__all__ = ["is_protected", "_unqualified_name"]


def is_protected(pkg: Package) -> bool:
    """Bu paket silinirse sistem zarar görür mü?

    Eski sözleşme birebir korunuyor: yalnızca CRITICAL seviyesi için
    True. CONTEXTUAL_RISK/NORMAL ikisi de False döner — tıpkı eski
    davranışta olduğu gibi (CONTEXTUAL_RISK bu fazda zaten hiçbir
    kural tarafından üretilmiyor, bkz. criticality.py docstring'i)."""
    return classify(pkg).tier is Tier.CRITICAL
