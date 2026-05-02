import tkinter as tk
from tkinter import scrolledtext, messagebox
import threading
import time
from bridge import UnifiedBridge

class TelemetryUI:
    def __init__(self, root):
        self.root = root
        self.root.title("SECURE UDP TELEMETRY - C&C DASHBOARD")
        self.root.geometry("700x550")
        self.root.configure(bg="#1a1a1a")

        # UI State
        self.bridge = None
        self.log_queue = []

        self.setup_styles()
        self.create_widgets()

    def setup_styles(self):
        self.btn_style = {"bg": "#333", "fg": "#00ff00", "font": ("Courier", 10, "bold"), "activebackground": "#00ff00"}
        self.lbl_style = {"bg": "#1a1a1a", "fg": "#00ff00", "font": ("Courier", 10)}

    def create_widgets(self):
        # --- Connection Header ---
        header = tk.Frame(self.root, bg="#222", pady=10)
        header.pack(fill="x")

        tk.Label(header, text="ROLE:", **self.lbl_style).grid(row=0, column=0, padx=5)
        self.role_var = tk.StringVar(value="1")
        tk.Radiobutton(header, text="Ground Station", variable=self.role_var, value="1", bg="#222", fg="white", selectcolor="#444").grid(row=0, column=1)
        tk.Radiobutton(header, text="Drone", variable=self.role_var, value="2", bg="#222", fg="white", selectcolor="#444").grid(row=0, column=2)

        tk.Label(header, text="TARGET IP:", **self.lbl_style).grid(row=0, column=3, padx=5)
        self.ip_entry = tk.Entry(header, bg="#333", fg="white", insertbackground="white")
        self.ip_entry.insert(0, "127.0.0.1")
        self.ip_entry.grid(row=0, column=4)

        self.conn_btn = tk.Button(header, text="START PROTOCOL", command=self.start_bridge, **self.btn_style)
        self.conn_btn.grid(row=0, column=5, padx=10)

        # --- Command Console ---
        main_body = tk.Frame(self.root, bg="#1a1a1a", pady=10)
        main_body.pack(fill="both", expand=True)

        # Left Side: Buttons
        btn_frame = tk.LabelFrame(main_body, text=" STANDARD COMMANDS ", bg="#1a1a1a", fg="#00ff00", font=("Courier", 10, "bold"))
        btn_frame.pack(side="left", fill="y", padx=10)

        commands = [
            ("MOVE FORWARD", "MOVE_F"),
            ("MOVE BACKWARD", "MOVE_B"),
            ("TURN LEFT", "TURN_L"),
            ("TURN RIGHT", "TURN_R"),
            ("HOVER", "HOVER"),
            ("LAND", "LAND"),
            ("EMERGENCY KILL", "KILL_S")
        ]

        for text, cmd in commands:
            btn = tk.Button(btn_frame, text=text, width=20, command=lambda c=cmd: self.send_cmd(c), **self.btn_style)
            btn.pack(pady=5, padx=5)

        # Right Side: Logs
        log_frame = tk.LabelFrame(main_body, text=" SECURE ENCRYPTED LOGS ", bg="#1a1a1a", fg="#00ff00", font=("Courier", 10, "bold"))
        log_frame.pack(side="right", fill="both", expand=True, padx=10)

        self.log_area = scrolledtext.ScrolledText(log_frame, bg="black", fg="#00ff00", font=("Courier", 9))
        self.log_area.pack(fill="both", expand=True)

    def log(self, message):
        timestamp = time.strftime("[%H:%M:%S] ")
        self.log_area.insert(tk.END, timestamp + message + "\n")
        self.log_area.see(tk.END)

    def start_bridge(self):
        role_type = 'ground_station' if self.role_var.get() == "1" else 'drone'
        target_ip = self.ip_entry.get()

        # AUTOMATIC PORT SWAP FOR LOCAL TESTING (127.0.0.1)
        # This prevents WinError 10048 when running both roles on one PC.
        is_local = (target_ip == "127.0.0.1" or target_ip.lower() == "localhost")
        
        if is_local:
            # Ground Station: Listens on 5056, Sends to 5055
            # Drone: Listens on 5055, Sends to 5056
            my_port = 5056 if role_type == 'ground_station' else 5055
            self.target_port = 5055 if role_type == 'ground_station' else 5056
        else:
            # Normal network operation
            my_port = 5055
            self.target_port = 5055

        try:
            # 1. Initialize the bridge (Identity + Rotator)
            from bridge import UnifiedBridge
            self.bridge = UnifiedBridge(role_type, target_ip if role_type == 'ground_station' else None, my_port)
            
            # 2. Re-configure the Socket to allow reuse and specific ports
            import socket
            self.bridge.tunnel.sock.close() # Close the default socket created in UnifiedBridge
            
            self.bridge.tunnel.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            
            # FORCE REUSE: This tells Windows to let us take the port even if it's "hanging"
            self.bridge.tunnel.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            
            # Bind to the calculated port
            self.bridge.tunnel.sock.bind(("0.0.0.0", my_port))
            
            self.log(f"SUCCESS: System active as {role_type.upper()}.")
            self.log(f"Listening on Port: {my_port} | Targeting Port: {self.target_port}")

            # 3. Start Handshake and Background Loops
            threading.Thread(target=self.run_protocol_logic, daemon=True).start()
            
            # Update UI state
            self.conn_btn.config(state="disabled", text="SYSTEM ONLINE", bg="#004400")
            
        except Exception as e:
            # If it still fails, show a helpful error
            import traceback
            print(traceback.format_exc()) # Print full error to your terminal/IDE console
            messagebox.showerror("Init Error", f"Port {my_port} is still locked.\n\nTry closing all Python windows or restarting your IDE.\n\nError: {e}")

    def send_cmd(self, cmd_str):
        """Updated send function to use the dynamic target_port."""
        if not self.bridge or not self.bridge.rotator.current_session_key:
            messagebox.showwarning("Warning", "Handshake not complete!")
            return
        
        # We send the command to the target_port we defined during start_bridge
        self.bridge.send_command(cmd_str, {"val": 100})
        # Note: We must ensure bridge.send_command uses self.target_port
        # Let's override that call here to be safe:
        self.bridge.tunnel.encrypt_and_send(
            {"cmd": cmd_str, "params": {"val": 100}, "t_sec": time.time()}, 
            (self.ip_entry.get(), self.target_port)
        )
        self.log(f"OUTBOUND: {cmd_str}")

    def run_protocol_logic(self):
        self.log("Attempting Ephemeral Handshake...")
        try:
            self.bridge.perform_handshake()
            self.log("HANDSHAKE SUCCESS. Session keys established.")
            
            # Start the background listeners we built in bridge.py
            threading.Thread(target=self.bridge.rotation_worker, daemon=True).start()
            
            # Custom listener to update UI
            while True:
                data, addr = self.bridge.tunnel.receive_and_decrypt()
                if data:
                    pkt_time = data.get("t_sec", 0)
                    if abs(time.time() - pkt_time) > 5:
                        self.log(f"![SECURITY] Expired packet dropped from {addr}")
                    else:
                        self.log(f"INBOUND: {data['cmd']} ({data['params']})")
        except Exception as e:
            self.log(f"![ERROR] {e}")

    def send_cmd(self, cmd_str):
        if not self.bridge or not self.bridge.rotator.current_session_key:
            messagebox.showwarning("Warning", "Handshake not complete!")
            return
        
        # Send to the target port we calculated
        self.bridge.tunnel.encrypt_and_send(
            {"cmd": cmd_str, "params": {"val": 100}, "t_sec": time.time()}, 
            (self.ip_entry.get(), self.target_port)
        )
        self.log(f"OUTBOUND: {cmd_str}")

if __name__ == "__main__":
    root = tk.Tk()
    app = TelemetryUI(root)
    root.mainloop()