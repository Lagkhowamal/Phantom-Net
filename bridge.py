import time
import threading
import sys
from identity import IdentityManager
from rotator import SessionRotator
from tunnel import SecureTunnel

# ==========================================
# CONFIGURATION
# ==========================================
LISTEN_PORT = 5055
ROTATION_SECONDS = 3600  # 1 Hour
TIME_WINDOW = 5          # 5-second validity window
MNEMONIC = "pill speed atom bright cabin high depth write weight dish verify dash"

class UnifiedBridge:
    def __init__(self, role, target_ip=None, listen_port=None):
        self.role = role # 'drone' or 'ground_station'
        self.target_ip = target_ip
        self.identity = IdentityManager(MNEMONIC)
        self.rotator = SessionRotator(self.identity, ROTATION_SECONDS)
        if listen_port is None:
            listen_port = LISTEN_PORT
        self.tunnel = SecureTunnel(self.rotator, listen_port)
        
        self.running = True

    def perform_handshake(self):
        """Initial bootstrap handshake logic."""
        print(f"[{self.role.upper()}] Initializing Handshake...")
        
        priv, pub, sig = self.rotator.create_handshake_packet()
        my_id_pub = bytes.fromhex(self.identity.get_public_keys()['signing_pub'])

        if self.role == 'ground_station':
            # Send initial proposal
            handshake_init = pub + sig + my_id_pub
            self.tunnel.sock.sendto(handshake_init, (self.target_ip, LISTEN_PORT))
            
            # Wait for response
            data, addr = self.tunnel.sock.recvfrom(2048)
            p_pub, p_sig, p_id = data[:32], data[32:96], data[96:128]
            self.rotator.verify_and_establish(p_pub, p_sig, p_id, priv)
        else:
            # Wait for proposal
            data, addr = self.tunnel.sock.recvfrom(2048)
            p_pub, p_sig, p_id = data[:32], data[32:96], data[96:128]
            
            # Send response
            handshake_resp = pub + sig + my_id_pub
            self.tunnel.sock.sendto(handshake_resp, addr)
            self.rotator.verify_and_establish(p_pub, p_sig, p_id, priv)

    def rotation_worker(self):
        """Background thread to handle hourly key swaps."""
        while self.running:
            if self.rotator.is_expired():
                print("\n[SYSTEM] Key window expired. Rotating...")
                self.perform_handshake()
            time.sleep(60)

    def send_command(self, cmd, params=None):
        """API wrapper for Time-Relative calls."""
        payload = {
            "cmd": cmd,
            "params": params or {},
            "t_sec": time.time() # The 'Time-Relative' anchor
        }
        self.tunnel.encrypt_and_send(payload, (self.target_ip, LISTEN_PORT))

    def listen_loop(self):
        """Main listener with timestamp validation."""
        print(f"[{self.role.upper()}] Protocol Active. Listening...")
        while self.running:
            try:
                data, addr = self.tunnel.receive_and_decrypt()
                if data:
                    # TIME-RELATIVE VALIDATION
                    pkt_time = data.get("t_sec", 0)
                    if abs(time.time() - pkt_time) > TIME_WINDOW:
                        print(f"[SECURITY] Rejected expired/replay packet from {addr}")
                        continue
                    
                    print(f"\n[RECEIVED] {data['cmd']} | Params: {data['params']}")
            except Exception as e:
                print(f"[ERROR] Loop error: {e}")

# ==========================================
# EXECUTION
# ==========================================
if __name__ == "__main__":
    mode = input("Enter Role (1 for Ground Station, 2 for Drone): ")
    
    if mode == "1":
        target = input("Enter Drone IP: ")
        bridge = UnifiedBridge('ground_station', target)
        bridge.perform_handshake()
        
        # Start background rotation and listener
        threading.Thread(target=bridge.rotation_worker, daemon=True).start()
        threading.Thread(target=bridge.listen_loop, daemon=True).start()
        
        # Simple interactive API
        while True:
            msg = input("Enter Command (e.g., MOVE_LEFT): ")
            bridge.send_command(msg, {"val": 10})
            
    else:
        bridge = UnifiedBridge('drone')
        bridge.perform_handshake()
        
        threading.Thread(target=bridge.rotation_worker, daemon=True).start()
        bridge.listen_loop()