"""
╔══════════════════════════════════════════════════════════════════════╗
║  node2.py  –  Servo Node (ZMQ Subscriber + Arduino)                 ║
║  รับค่า center-X จาก node1 แล้วสั่งงาน MG90 servo ผ่าน pyfirmata2  ║
║  Run: python node2.py                                                ║
╚══════════════════════════════════════════════════════════════════════╝

ติดตั้ง dependencies:
    pip install pyzmq pyfirmata2

Firmware ที่ต้องอัปโหลดลง Arduino ก่อน:
    Arduino IDE → File → Examples → Firmata → StandardFirmata → Upload
"""

# ── Standard library ────────────────────────────────────────────────────────
import json
import signal
import sys
import time

# ── Third-party ─────────────────────────────────────────────────────────────
try:
    import zmq
except ImportError:
    sys.exit("❌ ไม่พบ pyzmq       →  pip install pyzmq")

try:
    import pyfirmata2
except ImportError:
    sys.exit("❌ ไม่พบ pyfirmata2  →  pip install pyfirmata2")


# ══════════════════════════════════════════════════════════════════════════════
#  การตั้งค่า  (แก้ไขได้ตามต้องการ)
# ══════════════════════════════════════════════════════════════════════════════
COM_PORT        = "COM11"           # ✏️ เปลี่ยนตาม Device Manager (Windows)
                                    #    macOS/Linux ใช้ "/dev/ttyUSB0" หรือ
                                    #    "/dev/cu.usbmodem..." เป็นต้น
SERVO_PIN       = 11                 # Digital pin บน Arduino ที่ต่อ servo signal
ZMQ_ENDPOINT    = "tcp://localhost:5555"  # ต้องตรงกับ node1.py
ZMQ_TOPIC       = "board_shield"    # ต้องตรงกับ node1.py
FRAME_WIDTH     = 640               # ความกว้างเฟรม (ต้องตรงกับ node1.py)

# Exponential Moving Average – ลด jitter ของ servo
# 0.0 = servo ไม่ขยับเลย, 1.0 = ไม่ smooth ตอบสนองทันที, 0.3 = ค่าแนะนำ
SMOOTH_ALPHA    = 0.3

# มุมเริ่มต้น servo ตอนเปิดโปรแกรม (องศา)
SERVO_HOME      = 0

# ช่วง ZMQ recv timeout (ms) – ช่วยให้ Ctrl+C ทำงานได้แม้ไม่มีข้อความ
ZMQ_RECV_TIMEOUT_MS = 500


# ══════════════════════════════════════════════════════════════════════════════
#  Helper Functions
# ══════════════════════════════════════════════════════════════════════════════

def px_to_angle(x: int, width: int = FRAME_WIDTH) -> int:
    """
    แปลงตำแหน่ง pixel (0..width) → มุม servo (0..180°) แบบ linear + clamp

    ตัวอย่าง:
        px_to_angle(0)   → 0
        px_to_angle(320) → 90
        px_to_angle(640) → 180
    """
    angle = x * 180.0 / width
    return int(max(0, min(180, angle)))


def log(tag: str, msg: str) -> None:
    """พิมพ์ log พร้อม timestamp"""
    ts = time.strftime("%H:%M:%S")
    print(f"[{ts}][node2][{tag}] {msg}")


# ══════════════════════════════════════════════════════════════════════════════
#  ตั้งค่า ZMQ Subscriber
# ══════════════════════════════════════════════════════════════════════════════
print(f"\n{'─'*60}")
zmq_ctx    = zmq.Context()
subscriber = zmq_ctx.socket(zmq.SUB)

# RCVTIMEO: หยุดรอสูงสุด N ms ต่อ recv – ทำให้ while loop ตรวจ SIGINT ได้
subscriber.setsockopt(zmq.RCVTIMEO, ZMQ_RECV_TIMEOUT_MS)

# Subscribe เฉพาะ topic นี้ (bytes)
subscriber.setsockopt(zmq.SUBSCRIBE, ZMQ_TOPIC.encode("utf-8"))

subscriber.connect(ZMQ_ENDPOINT)
log("ZMQ", f"✅ SUB connected → {ZMQ_ENDPOINT}  topic='{ZMQ_TOPIC}'")


# ══════════════════════════════════════════════════════════════════════════════
#  เชื่อมต่อ Arduino ผ่าน pyfirmata2
# ══════════════════════════════════════════════════════════════════════════════
log("Arduino", f"🔌 กำลังเชื่อมต่อ {COM_PORT} ...")
log("Arduino", "   (รอสักครู่ – Arduino จะ reset ตอนเชื่อมต่อ Serial)")

try:
    board = pyfirmata2.Arduino(COM_PORT)
except Exception as exc:
    log("Arduino", f"❌ เชื่อมต่อไม่ได้: {exc}")
    log("Arduino", "   แก้ไข:")
    log("Arduino", "   1. เปิด Device Manager → Ports (COM & LPT) ดู COM ที่ถูกต้อง")
    log("Arduino", "   2. เปลี่ยน COM_PORT ให้ตรง")
    log("Arduino", "   3. ตรวจสอบว่าอัปโหลด StandardFirmata ลง Arduino แล้ว")
    log("Arduino", "   4. ตรวจสอบว่าไม่มีโปรแกรมอื่น (Arduino IDE Serial Monitor) ใช้พอร์ตอยู่")
    subscriber.close()
    zmq_ctx.term()
    sys.exit(1)

# รอให้ board พร้อม
time.sleep(2)

# ── ตั้งค่า Servo Pin ────────────────────────────────────────────────────────
# รูปแบบ pyfirmata2: "d:<pin>:s"  (d=digital, s=servo)
# NOTE: ใน spec เขียน "d:7:s" แต่ pin จริงคือ 9  → ใช้ d:9:s
try:
    servo = board.get_pin(f"d:{SERVO_PIN}:s")
except Exception as exc:
    log("Arduino", f"❌ ตั้งค่า servo pin {SERVO_PIN} ไม่ได้: {exc}")
    board.exit()
    subscriber.close()
    zmq_ctx.term()
    sys.exit(1)

# เริ่มต้น servo ที่ตำแหน่งกลาง
servo.write(SERVO_HOME)
time.sleep(0.5)   # ให้ servo เคลื่อนไปถึงจุดเริ่มต้น

log("Arduino", f"✅ Servo พร้อม  |  pin=D{SERVO_PIN}  home={SERVO_HOME}°")
print(f"{'─'*60}\n")


# ══════════════════════════════════════════════════════════════════════════════
#  Graceful SIGINT Shutdown (Ctrl+C)
# ══════════════════════════════════════════════════════════════════════════════
_running = True

def _handle_sigint(sig, frame):
    """รับสัญญาณ Ctrl+C แล้วตั้งค่า flag ให้ลูปหลักออก"""
    global _running
    print()   # ขึ้นบรรทัดใหม่หลัง ^C
    log("SIGINT", "🛑 รับสัญญาณหยุด – กำลังปิดโปรแกรมอย่างปลอดภัย ...")
    _running = False

signal.signal(signal.SIGINT, _handle_sigint)


# ══════════════════════════════════════════════════════════════════════════════
#  ลูปหลัก
# ══════════════════════════════════════════════════════════════════════════════
log("LOOP", f"🚀 เริ่มรับข้อมูล  |  กด Ctrl+C เพื่อหยุด")

current_smooth  = float(SERVO_HOME)   # สถานะ EMA ปัจจุบัน
recv_count      = 0
last_angle      = -1                  # ป้องกันการ write ซ้ำค่าเดิม

try:
    while _running:

        # ── รับข้อความจาก ZMQ (จะ timeout ทุก RCVTIMEO ms ถ้าไม่มีข้อมูล) ──
        try:
            raw_msg = subscriber.recv_string()
        except zmq.Again:
            # ไม่มีข้อความในช่วง timeout – วนลูปต่อ (ช่วยให้ Ctrl+C ทำงาน)
            continue
        except zmq.ZMQError as exc:
            log("ZMQ", f"⚠️  recv error: {exc}")
            continue

        recv_count += 1

        # ── แยก topic ออกจาก JSON payload ───────────────────────────────────
        try:
            topic, json_payload = raw_msg.split(" ", 1)
        except ValueError:
            log("PARSE", f"⚠️  รูปแบบข้อความผิด (ไม่มี space): {raw_msg!r}")
            continue

        # ── แปลง JSON → dict ─────────────────────────────────────────────────
        try:
            data = json.loads(json_payload)
            x    = int(data["x"])
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            log("PARSE", f"⚠️  JSON ผิดพลาด ({exc}): {json_payload!r}")
            continue

        # ── ตรวจ range ───────────────────────────────────────────────────────
        if not (0 <= x <= FRAME_WIDTH):
            log("RANGE", f"⚠️  x={x} อยู่นอกช่วง [0, {FRAME_WIDTH}] – ข้ามเฟรมนี้")
            continue

        # ── แปลง pixel → มุม ─────────────────────────────────────────────────
        target_angle = px_to_angle(x)

        # ── EMA Smoothing (ลด jitter) ─────────────────────────────────────────
        # current_smooth = current_smooth + α × (target - current_smooth)
        current_smooth = current_smooth + SMOOTH_ALPHA * (target_angle - current_smooth)
        angle_write    = int(round(current_smooth))
        angle_write    = max(0, min(180, angle_write))  # clamp ขั้นสุดท้าย

        # ── Write ไปยัง Servo (เฉพาะเมื่อมุมเปลี่ยน ป้องกัน jitter เล็กน้อย) ──
        if angle_write != last_angle:
            servo.write(angle_write)
            last_angle = angle_write

        log(
            "SERVO",
            f"recv#{recv_count:>4}  x={x:>3}px  "
            f"target={target_angle:>3}°  "
            f"smooth={current_smooth:>6.2f}°  "
            f"→ write={angle_write:>3}°"
        )

# ══════════════════════════════════════════════════════════════════════════════
#  Cleanup – รันเสมอแม้มี exception
# ══════════════════════════════════════════════════════════════════════════════
finally:
    log("CLEANUP", f"📊 สถิติ: รับข้อมูลทั้งหมด {recv_count} ครั้ง")

    # คืน servo กลับตำแหน่งกลาง
    try:
        log("CLEANUP", f"↩️  คืน servo กลับ {SERVO_HOME}° ...")
        servo.write(SERVO_HOME)
        time.sleep(0.8)   # ให้ servo เคลื่อนที่ถึงก่อน
    except Exception as exc:
        log("CLEANUP", f"⚠️  write home ไม่ได้: {exc}")

    # ปิด Arduino connection
    try:
        board.exit()
        log("CLEANUP", "✅ ปิด Arduino board แล้ว")
    except Exception as exc:
        log("CLEANUP", f"⚠️  board.exit() error: {exc}")

    # ปิด ZMQ
    try:
        subscriber.close()
        zmq_ctx.term()
        log("CLEANUP", "✅ ปิด ZMQ socket แล้ว")
    except Exception as exc:
        log("CLEANUP", f"⚠️  ZMQ cleanup error: {exc}")

    log("CLEANUP", "🏁 ปิดโปรแกรมเรียบร้อย")
