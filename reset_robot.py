import pyfirmata2
import time

# ตั้งค่าพอร์ต
board = pyfirmata2.Arduino("COM11")

# นิยามขาพิน
gripper  = board.get_pin('d:10:s')
base     = board.get_pin('d:11:s')
shoulder = board.get_pin('d:12:s')
elbow    = board.get_pin('d:13:s')

print("🏠 กำลังสั่งรีเซ็ตมอเตอร์ทุกตัวกลับสู่ตำแหน่งเริ่มต้น...")

# สั่งค่าเริ่มต้น (Home Position)
gripper.write(20)  # อ้า
base.write(90)     # หน้าตรง
shoulder.write(20) # ยกขึ้น
elbow.write(70)    # พับเก็บ

time.sleep(2) # รอให้มอเตอร์ขยับเข้าที่
board.exit()
print("✅ รีเซ็ตเรียบร้อยแล้ว! ถอดสายหรือลองรัน node22.py ใหม่ได้เลย")