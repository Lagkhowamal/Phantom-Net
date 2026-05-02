import time
import threading
import logging
from cryptography.hazmat.primitives.asymmetric import x25519, ed25519
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')

class SessionRotator:
    def __init__(self, identity_manager, rotation_interval=3600):
        self.identity = identity_manager
        self.interval = rotation_interval
        self.current_session_key = None
        self.last_rotation = 0
        
        # Threading control
        self._stop_event = threading.Event()
        self.lock = threading.Lock()

    def derive_session_key(self, shared_secret):
        """Uses HKDF to derive a high-entropy 32-byte session key."""
        return HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=None,
            info=b"telemetry-session-v1",
        ).derive(shared_secret)

    def create_handshake_packet(self):
        """
        Generates an ephemeral X25519 key and signs it with the 
        Master Identity key to prevent Man-in-the-Middle.
        """
        # 1. Generate ephemeral key for this hour
        ephemeral_private = x25519.X25519PrivateKey.generate()
        ephemeral_public = ephemeral_private.public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw
        )

        # 2. Sign the ephemeral public key with Master Identity (Ed25519)
        signature = self.identity.identity_sign_key.sign(ephemeral_public)

        return ephemeral_private, ephemeral_public, signature

    def verify_and_establish(self, peer_ephemeral_pub_bytes, peer_signature, peer_identity_pub_bytes, local_ephemeral_private):
        """
        Verifies the peer's identity and performs X25519 exchange.
        """
        try:
            # 1. Reconstruct peer's Identity Public Key
            peer_identity_pub = ed25519.Ed25519PublicKey.from_public_bytes(peer_identity_pub_bytes)
            
            # 2. Verify the signature on the ephemeral key
            peer_identity_pub.verify(peer_signature, peer_ephemeral_pub_bytes)
            
            # 3. Perform Key Exchange
            peer_ephemeral_pub = x25519.X25519PublicKey.from_public_bytes(peer_ephemeral_pub_bytes)
            shared_secret = local_ephemeral_private.exchange(peer_ephemeral_pub)
            
            # 4. Finalize Session Key
            with self.lock:
                self.current_session_key = self.derive_session_key(shared_secret)
                self.last_rotation = time.time()
            
            logging.info("New Session Key established successfully.")
            return True
        except Exception as e:
            logging.error(f"Handshake failed: {e}")
            return False

    def is_expired(self):
        """Checks if the 1-hour window has passed."""
        if self.current_session_key is None:
            return True
        return (time.time() - self.last_rotation) >= self.interval

# ==========================================
# CONCEPTUAL HANDSHAKE FLOW
# ==========================================
# Computer A (Ground Station) -> [Ephemeral_Pub_A + Signature_A] -> Computer B (Drone)
# Computer B (Drone) -> [Ephemeral_Pub_B + Signature_B] -> Computer A (Ground Station)
#
# Both verify signatures -> Both exchange -> Both derive SAME Session Key.