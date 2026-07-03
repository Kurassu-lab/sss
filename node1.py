"""
╔══════════════════════════════════════════════════════════════════════╗
║  node1.py  –  Detection Node (ZMQ Publisher)                        ║
║  ตรวจจับ 'board_shield' ด้วย YOLOv8n แล้วส่งค่า center-X ผ่าน ZMQ  ║
║  Run: python node1.py                                                ║
╚══════════════════════════════════════════════════════════════════════╝

ติดตั้ง dependencies:
    pip install ultralytics opencv-python pyzmq
"""

# ── Standard library ────────────────────────────────────────────────────────
import json
import sys
import time

# ── Third-party ─────────────────────────────────────────────────────────────
try:
    import cv2
except ImportError:
    sys.exit("❌ ไม่พบ opencv-python  →  pip install opencv-python")

try:
    import zmq
except ImportError:
    sys.exit("❌ ไม่พบ pyzmq          →  pip install pyzmq")

try:
    from ultralytics import YOLO
except ImportError:
    sys.exit("❌ ไม่พบ ultralytics    →  pip install ultralytics")


# ══════════════════════════════════════════════════════════════════════════════
#  การตั้งค่า  (แก้ไขได้ตามต้องการ)
# ══════════════════════════════════════════════════════════════════════════════
MODEL_PATH      = "best.pt"        # ไฟล์ weight ที่เทรนเอง
TARGET_CLASS    = "board_shield"   # ชื่อ class ที่ต้องการตรวจจับ
CAMERA_INDEX    = 0                # 0 = กล้องหลัก, เปลี่ยนเป็น 1/2 ถ้าไม่พบ
FRAME_WIDTH     = 640              # ความกว้างเฟรม (px)
FRAME_HEIGHT    = 480              # ความสูงเฟรม (px)
CONF_THRESHOLD  = 0.50             # ความมั่นใจขั้นต่ำ 0.0–1.0
ZMQ_ENDPOINT    = "tcp://0.0.0.0:5555"  # ที่อยู่ ZMQ PUB
ZMQ_TOPIC       = "board_shield"   # topic ที่ใช้ส่ง

# สี bounding box (BGR)
COLOR_BOX       = (0, 255, 0)      # เขียว
COLOR_CENTER    = (0, 0, 255)      # แดง
COLOR_NO_DETECT = (128, 128, 128)  # เทา (แสดงตอนไม่พบ)


# ══════════════════════════════════════════════════════════════════════════════
#  โหลดโมเดล YOLOv8
# ══════════════════════════════════════════════════════════════════════════════
print(f"\n{'─'*60}")
print(f"[node1] 🔄 กำลังโหลดโมเดล: {MODEL_PATH}")
try:
    model = YOLO(MODEL_PATH)
except FileNotFoundError:
    sys.exit(
        f"❌ ไม่พบไฟล์ {MODEL_PATH}\n"
        "   → วางไฟล์ best.pt ไว้ในโฟลเดอร์เดียวกับ node1.py\n"
        "   → หรือเปลี่ยน MODEL_PATH ให้ตรงกับ path จริง"
    )

# แสดง class ทั้งหมดในโมเดล
class_names = list(model.names.values())
print(f"[node1] ✅ โหลดโมเดลสำเร็จ")
print(f"[node1] 📋 คลาสในโมเดล ({len(class_names)} คลาส): {class_names}")

# ตรวจสอบว่า target class มีในโมเดลจริง
if TARGET_CLASS not in class_names:
    print(
        f"[node1] ⚠️  คำเตือน: '{TARGET_CLASS}' ไม่พบในโมเดล!\n"
        f"         คลาสที่มี: {class_names}\n"
        f"         แก้ไข TARGET_CLASS ให้ตรงกับชื่อจริงในโมเดล"
    )


# ══════════════════════════════════════════════════════════════════════════════
#  ตั้งค่า ZMQ Publisher
# ══════════════════════════════════════════════════════════════════════════════
zmq_ctx   = zmq.Context()
publisher = zmq_ctx.socket(zmq.PUB)
publisher.bind(ZMQ_ENDPOINT)
print(f"\n[node1] 📡 ZMQ PUB bound ที่ {ZMQ_ENDPOINT}")
print(f"[node1]    Topic: '{ZMQ_TOPIC}'")

# Slow-joiner guard: ให้เวลา subscriber เชื่อมต่อก่อนส่งข้อมูล
time.sleep(0.8)


# ══════════════════════════════════════════════════════════════════════════════
#  เปิดกล้อง
# ══════════════════════════════════════════════════════════════════════════════
print(f"\n[node1] 📷 กำลังเปิดกล้อง index={CAMERA_INDEX} ...")
cap = cv2.VideoCapture(CAMERA_INDEX, cv2.CAP_DSHOW)  # CAP_DSHOW เร็วกว่าบน Windows
if not cap.isOpened():
    # ลอง index อื่น
    cap = cv2.VideoCapture(CAMERA_INDEX)
if not cap.isOpened():
    publisher.close()
    zmq_ctx.term()
    sys.exit(
        f"❌ เปิดกล้อง index={CAMERA_INDEX} ไม่ได้\n"
        "   → ลองเปลี่ยน CAMERA_INDEX = 1 หรือ 2\n"
        "   → ตรวจสอบว่ากล้องเสียบ USB และ Windows รู้จักกล้อง\n"
        "   → ปิดโปรแกรมอื่นที่ใช้กล้องอยู่ (Zoom, Teams ฯลฯ)"
    )

cap.set(cv2.CAP_PROP_FRAME_WIDTH,  FRAME_WIDTH)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)
cap.set(cv2.CAP_PROP_FPS, 30)

actual_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
actual_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
print(f"[node1] ✅ กล้องเปิดสำเร็จ (จริง: {actual_w}×{actual_h})")
print(f"\n[node1] 🚀 เริ่มตรวจจับ  |  กด 'q' เพื่อออก\n{'─'*60}\n")


# ══════════════════════════════════════════════════════════════════════════════
#  ลูปหลัก
# ══════════════════════════════════════════════════════════════════════════════
frame_count  = 0
publish_count = 0

try:
    while True:
        ret, frame = cap.read()
        if not ret:
            print("[node1] ⚠️  อ่านภาพไม่ได้ – ข้ามเฟรมนี้")
            time.sleep(0.05)
            continue

        frame_count += 1

        # ── Inference (verbose=False ลดการ print ซ้ำ) ──────────────────────
        results = model(frame, verbose=False)[0]

        # ── หา 'board_shield' กล่องที่มั่นใจสูงสุด ─────────────────────────
        best_box  = None
        best_conf = 0.0

        for box in results.boxes:
            conf   = float(box.conf)
            cls_id = int(box.cls)
            label  = model.names[cls_id]

            if label == TARGET_CLASS and conf >= CONF_THRESHOLD:
                if conf > best_conf:
                    best_conf = conf
                    best_box  = box

        # ── ตรวจพบ board_shield ──────────────────────────────────────────────
        if best_box is not None:
            x1, y1, x2, y2 = map(int, best_box.xyxy[0])
            cx = (x1 + x2) // 2   # center-X ที่จะส่งไป node2
            cy = (y1 + y2) // 2

            # ── ส่ง JSON ผ่าน ZMQ ──────────────────────────────────────────
            payload = json.dumps({"x": cx, "frame": frame_count})
            publisher.send_string(f"{ZMQ_TOPIC} {payload}")
            publish_count += 1
            print(
                f"[node1] 📤 frame={frame_count:>5}  "
                f"box=({x1},{y1})→({x2},{y2})  "
                f"cx={cx:>3}px  conf={best_conf:.2f}  "
                f"→ ส่ง: {payload}"
            )

            # ── วาด bounding box ────────────────────────────────────────────
            cv2.rectangle(frame, (x1, y1), (x2, y2), COLOR_BOX, 2)
            cv2.circle(frame, (cx, cy), 6, COLOR_CENTER, -1)

            # ── label ──────────────────────────────────────────────────────
            label_text = f"{TARGET_CLASS} {best_conf:.2f}  cx={cx}"
            (tw, th), _ = cv2.getTextSize(
                label_text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2
            )
            by = max(y1 - 4, th + 4)
            cv2.rectangle(
                frame,
                (x1, by - th - 4), (x1 + tw + 4, by + 2),
                COLOR_BOX, -1          # พื้นหลังสี
            )
            cv2.putText(
                frame, label_text,
                (x1 + 2, by - 2),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2  # ตัวอักษรดำ
            )

            # ── เส้นแนวตั้งบอก center-X ────────────────────────────────────
            cv2.line(
                frame,
                (cx, 0), (cx, frame.shape[0]),
                (0, 200, 255), 1, cv2.LINE_AA
            )

        else:
            # ไม่พบ – แสดงข้อความแจ้ง
            cv2.putText(
                frame,
                f"Searching '{TARGET_CLASS}'...",
                (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, COLOR_NO_DETECT, 2
            )

        # ── แสดง frame counter ────────────────────────────────────────────
        cv2.putText(
            frame,
            f"Frame: {frame_count}  Published: {publish_count}",
            (10, frame.shape[0] - 10),
            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1
        )

        cv2.imshow("node1 – YOLOv8 board_shield Detection  [q=quit]", frame)

        if cv2.waitKey(1) & 0xFF == ord('q'):
            print(f"\n[node1] 🛑 กด q – ปิดโปรแกรม  (ส่งทั้งหมด {publish_count} ครั้ง)")
            break

# ══════════════════════════════════════════════════════════════════════════════
#  Cleanup (รันเสมอแม้เกิด exception)
# ══════════════════════════════════════════════════════════════════════════════
finally:
    cap.release()
    cv2.destroyAllWindows()
    publisher.close()
    zmq_ctx.term()
    print("[node1] ✅ คืน resource ครบแล้ว  (cap / cv2 / zmq)")
