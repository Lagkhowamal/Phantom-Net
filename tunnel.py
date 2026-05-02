import socket
import json
import secrets
import hmac
import hashlib
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

class SecureTunnel:
    def __init__(self, rotator, listen_port=5055):
        self.rotator = rotator
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("0.0.0.0", listen_port))
        
    def _get_fib_stream(self, length, entropy_seed):
        """
        Implements F(n) = F(n-1) + F(n-2) + entropy.
        The 'entropy' is derived from a keyed hash of the nonce.
        """
        # Generate deterministic entropy bytes for this specific packet
        entropy_pool = hmac.new(entropy_seed, b"fib-entropy", hashlib.sha256).digest()
        
        stream = bytearray()
        f_prev, f_curr = 1, 1
        
        for i in range(length):
            # Pull 1 byte of entropy from our pool (looping if needed)
            entropy_byte = entropy_pool[i % len(entropy_pool)]
            
            # The Formula: F(n) = F(n-1) + F(n-2) + entropy
            f_next = (f_prev + f_curr + entropy_byte) % 256
            stream.append(f_next)
            
            # Update state
            f_prev, f_curr = f_curr, f_next
            
        return stream

    def obfuscate(self, data, nonce):
        """Applies the Fibonacci stream to the encrypted data."""
        fib_stream = self._get_fib_stream(len(data), nonce)
        return bytes([b ^ f for b, f in zip(data, fib_stream)])

    def encrypt_and_send(self, payload_dict, target_addr):
        """
        1. Encrypts JSON payload
        2. Obfuscates with Fibonacci + Entropy
        3. Sends over UDP
        """
        if self.rotator.current_session_key is None:
            raise Exception("No active session key. Perform handshake first.")

        # Convert to JSON bytes
        plaintext = json.dumps(payload_dict).encode()
        
        # AEAD Encryption (ChaCha20-Poly1305)
        cipher = ChaCha20Poly1305(self.rotator.current_session_key)
        nonce = secrets.token_bytes(12)
        ciphertext = cipher.encrypt(nonce, plaintext, None)
        
        # Obfuscation Layer
        obfuscated_payload = self.obfuscate(ciphertext, nonce)
        
        # Construct Final Packet: [Nonce (12B)] + [Obfuscated Data]
        final_packet = nonce + obfuscated_payload
        self.sock.sendto(final_packet, target_addr)

    def receive_and_decrypt(self):
        """Receives, de-obfuscates, and decrypts a packet."""
        data, addr = self.sock.recvfrom(65535)
        
        if len(data) < 13: # Minimum 12B nonce + 1B payload
            return None, addr

        # 1. Extract Nonce
        nonce = data[:12]
        obfuscated_payload = data[12:]
        
        # 2. De-obfuscate (XOR is its own inverse)
        ciphertext = self.obfuscate(obfuscated_payload, nonce)
        
        # 3. Decrypt
        try:
            cipher = ChaCha20Poly1305(self.rotator.current_session_key)
            plaintext = cipher.decrypt(nonce, ciphertext, None)
            return json.loads(plaintext.decode()), addr
        except Exception as e:
            print(f"[SECURITY] Decryption failed or packet tampered: {e}")
            return None, addr