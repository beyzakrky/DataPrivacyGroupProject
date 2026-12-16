import hashlib
import secrets
import random
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives import serialization


class ECDHParty:
    """
    Curve25519 (X25519) üzerinde C/Rust hızlandırmalı
    Değişmeli Şifreleme (Commutative Encryption) tabanlı PSI-CA tarafı.
    """
    def __init__(self, name: str):
        self.name = name
        # Tarafa özgü rastgele 32-byte (256-bit) gizli skaler anahtar
        self._private_key = X25519PrivateKey.generate()

    def _hash_to_curve_bytes(self, item: str) -> X25519PublicKey:
        """
        Verilen string ifadeyi (e-posta/telefon) SHA-256 ile 32-byte'lık
        Curve25519 noktasına (u-koordinatı) dönüştürür.
        """
        digest = hashlib.sha256(item.strip().encode("utf-8")).digest()
        return X25519PublicKey.from_public_bytes(digest)

    def mask_raw_items(self, items: list[str]) -> list[bytes]:
        """1. Adım: Ham verileri eğri noktasına çevirir, gizli anahtarıyla çarpar ve karıştırır."""
        masked_points = []
        for item in items:
            point = self._hash_to_curve_bytes(item)
            # Skaler çarpım: a * H(x)
            shared_secret = self._private_key.exchange(point)
            masked_points.append(shared_secret)

        random.SystemRandom().shuffle(masked_points)
        return masked_points

    def double_mask_points(self, external_points: list[bytes]) -> list[bytes]:
        """2. Adım: Karşı taraftan gelen noktaları kendi gizli anahtarıyla tekrar çarpar."""
        double_masked = []
        for point_bytes in external_points:
            point = X25519PublicKey.from_public_bytes(point_bytes)
            # İkinci skaler çarpım: b * (a * H(x))
            re_masked = self._private_key.exchange(point)
            double_masked.append(re_masked)

        random.SystemRandom().shuffle(double_masked)
        return double_masked


def run_psi_ca_protocol(items_a: list[str], items_b: list[str]) -> int:
    """
    Şirket A ve Şirket B arasında uçtan uca X25519 ECDH PSI-CA protokolünü çalıştırır
    ve yalnızca ortak müşteri sayısını (Cardinality) döndürür.
    """
    company_a = ECDHParty("Sirket_A")
    company_b = ECDHParty("Sirket_B")

    # 1. Tur: A kendi verilerini maskeler ve B'ye yollar
    a_masked = company_a.mask_raw_items(items_a)

    # 2. Tur: B kendi verilerini maskeler ve A'dan gelenleri tekrar maskeler
    b_masked = company_b.mask_raw_items(items_b)
    ab_masked = company_b.double_mask_points(a_masked)

    # 3. Tur: A, B'den gelen maskeli verileri tekrar maskeler
    ba_masked = company_a.double_mask_points(b_masked)

    # Kesişim Sayımı: X25519 değişmeli olduğu için (a * b * H(x)) == (b * a * H(x))
    return len(set(ab_masked).intersection(set(ba_masked)))