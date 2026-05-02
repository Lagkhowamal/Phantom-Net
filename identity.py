import hashlib
from mnemonic import Mnemonic
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ed25519, x25519
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

class IdentityManager:
    def __init__(self, mnemonic_phrase=None, passphrase=""):
        """
        Initialize identity from a BIP39 mnemonic.
        Automatically fixes spacing and handles invalid phrases gracefully.
        """
        self.mnemo = Mnemonic("english")
        
        # 1. Clean the phrase (Remove extra spaces/newlines)
        if mnemonic_phrase:
            mnemonic_phrase = " ".join(mnemonic_phrase.split()).lower()

        # 2. Validate the phrase
        if mnemonic_phrase is None or not self.mnemo.check(mnemonic_phrase):
            print("\n[!] WARNING: Provided mnemonic was invalid or missing.")
            self.mnemonic = self.mnemo.generate(strength=128)
            print(f"[!] NEW VALID PHRASE GENERATED: \n\n{self.mnemonic}\n")
            print("[!] Copy this phrase to your other computer's bridge.py file.\n")
        else:
            self.mnemonic = mnemonic_phrase

        # 3. Convert Mnemonic + Passphrase to a 64-byte Seed
        self.seed = self.mnemo.to_seed(self.mnemonic, passphrase=passphrase)
        
        # 4. Derive Keys
        self._derive_keys()

    def _derive_keys(self):
        """Derives deterministic keys using PBKDF2 to separate concerns."""
        # Derive Ed25519 for Identity Signing
        kdf_ed = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=b"identity_sig_v1",
            iterations=100000,
        )
        ed_private_bytes = kdf_ed.derive(self.seed)
        self.identity_sign_key = ed25519.Ed25519PrivateKey.from_private_bytes(ed_private_bytes)

        # Derive X25519 for Static Key Exchange
        kdf_x = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=b"identity_exch_v1",
            iterations=100000,
        )
        x_private_bytes = kdf_x.derive(self.seed)
        self.identity_exch_key = x25519.X25519PrivateKey.from_private_bytes(x_private_bytes)

    def get_public_keys(self):
        """Returns public keys as hex strings for the handshake."""
        sign_pub = self.identity_sign_key.public_key().public_bytes(
            encoding=Encoding.Raw,
            format=PublicFormat.Raw
        )
        exch_pub = self.identity_exch_key.public_key().public_bytes(
            encoding=Encoding.Raw,
            format=PublicFormat.Raw
        )
        return {
            "signing_pub": sign_pub.hex(),
            "exchange_pub": exch_pub.hex()
        }

# ==========================================
# TEST RUN
# ==========================================
if __name__ == "__main__":
    # Test with a known valid phrase
    VALID_SAMPLE = "pill speed atom bright cabin high depth write weight dish verify dash"
    
    try:
        identity = IdentityManager(VALID_SAMPLE)
        keys = identity.get_public_keys()
        print("--- IDENTITY INITIALIZED ---")
        print(f"Public Sign Key: {keys['signing_pub']}")
    except Exception as e:
        print(f"Critical Identity Error: {e}")