import sys
import time
import zmq
import cv2
import numpy as np
import pyfirmata2
import itertools # 👑 เพิ่มเข้ามาเพื่อใช้คำนวณหาชุดสล็อตภาพรวมที่ดีที่สุด
from PyQt6.QtWidgets import QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel
from PyQt6.QtCore import QTimer, Qt, QThread
from PyQt6.QtGui import QPixmap, QImage
from multiprocessing import freeze_support




# ==============================================================================
# คลาส RobotController: จัดการส่วนการประมวลผลภาพ (OpenCV) และสั่งงานฮาร์ดแวร์ (Arduino)
# ==============================================================================
class RobotController:
    # --- การตั้งค่าพอร์ตและพินอินพุต/เอาต์พุตของ Arduino ---
    ARDUINO_PORT = "COM11"           # ชื่อพอร์ตที่เชื่อมต่อกับบอร์ด Arduino
    PIN_SERVO_CAMERA = 9            # พินดิจิทัล 9 สำหรับควบคุม Servo มอเตอร์ของกล้อง
    PIN_SERVO_BASE = 11             # พินดิจิทัล 10 สำหรับควบคุม Servo มอเตอร์ฐานแขนกล
    PIN_SERVO_LIFT = 13             # พินดิจิทัล 11 สำหรับควบคุม Servo มอเตอร์ยกแขน (Lift)
    PIN_SERVO_REACH = 12            # พินดิจิทัล 12 สำหรับควบคุม Servo มอเตอร์ยืดแขน (Reach)
    PIN_SERVO_GRIPPER = 10          # พินดิจิทัล 13 สำหรับควบคุม Servo มอเตอร์ตัวคีบ (Gripper)




    # --- ค่าตำแหน่งช่องพิกัดทางกายภาพของฐานแขนกล (หน่วยเป็นองศา) ---
    FIXED_SLOTS = [60, 79, 99, 116, 138]




    # --- การตั้งค่ามุมองศามาตรฐานของเซอร์โวมอเตอร์แต่ละแกน ---
    HOME_LIFT_ANGLE = 70            # มุมยกแขนในท่าเตรียมพร้อม (Home)
    HOME_REACH_ANGLE = 100           # มมุมยืดแขนในท่าเตรียมพร้อม (Home)
    HOME_GRIPPER_ANGLE = 100         # มุมตัวคีบในท่าเตรียมพร้อม (หุบเล็กน้อย)
    PICKUP_LIFT_ANGLE = 160          # มุมยกแขนลงไปในระดับคีบวัตถุ
    PICKUP_REACH_ANGLE = 68         # มุมยืดแขนออกไปในระดับคีบวัตถุ
   
    GRIPPER_OPEN_ANGLE_NORMAL = 100  # มุมกางตัวคีบปกติ (เมื่อฐานหมุนไปฝั่งขวา <= 90 องศา)
    GRIPPER_OPEN_ANGLE_WIDE = 100    # มุมกางตัวคีบกว้างเป็นพิเศษ (เมื่อฐานหมุนไปฝั่งซ้าย > 90 องศา)
    GRIPPER_CLOSE_ANGLE = 5         # มุมหนีบจับวัตถุ (หนีบแน่นสุด)
    DROP_LIFT_ANGLE = 130         # มุมยกแขนขณะนำวัตถุไปปล่อย
    DROP_REACH_ANGLE = 3            # มุมยืดแขนขณะนำวัตถุไปปล่อย
    DROP_LIFT_ANGLE1 = 130
    DROP_REACH_ANGLE1 = 3

    # --- การตั้งค่าพารามิเตอร์ระบบประมวลผลภาพ (Computer Vision) ---
    WEBCAM_INDEX = 1                # ลำดับของกล้องเว็บแคมที่จะใช้งาน (0 คือกล้องหลัก)
    MIN_AREA_THRESHOLD = 300        # ขนาดพื้นที่พิกเซลต่ำสุดของวัตถุที่จะตรวจจับ (เพื่อคัดกรอง Noise)
    MAX_AREA_THRESHOLD = 8000       # ขนาดพื้นที่พิกเซลสูงสุดของวัตถุที่จะตรวจจับ
   
    # 🛠️ [แก้ไข] เพิ่มขอบเขตองศาการมองเห็นของกล้อง (Camera Field of View) เพื่อปลดล็อก Hard Cap 120 องศาเดิม
    CAMERA_FOV = 85.0               # ปรับเพิ่มขึ้นเพื่อให้คำนวณพิกัดริมขอบจอ (เช่น ช่อง 125) ได้แม่นยำยิ่งขึ้น




    # --- ค่าสัมประสิทธิ์ชดเชยความแม่นยำของมุมฐานด้วยสมการเส้นตรง (Linear Calibration) ---
    CALIBRATION_SLOPE = -0.9217     # ค่าความชัน (Slope) ของตัวแปรมุมพิกเซลไปเป็นองศาจริง
    CALIBRATION_INTERCEPT = 172.56  # จุดตัดแกน Y (Intercept) เพื่อชดเชยมุมเยื้องทางกายภาพ
   
    # --- พิกัดช่วงสี HSV สำหรับคัดแยกวัตถุ (ขอบเขตสี ต่ำสุด - สูงสุด) ---
    COLOR_RANGES = {
        "Green": (np.array([0, 153, 102]), np.array([101, 210, 239])),     # ช่วงสีเขียว
        "Blue": (np.array([93, 116, 72]), np.array([180, 255, 255])),    # ช่วงสีน้ำเงิน
        "Yellow": (np.array([0, 55, 183]), np.array([180, 255, 255])),     # ช่วงสีเหลือง
        "Red1": (np.array([0, 153, 102]), np.array([180, 255, 255])),       # ช่วงสีแดงที่ 1 (ต้นแถว HSV)
        "Red2": (np.array([170, 153, 102]), np.array([180, 255, 255]))      # ช่วงสีแดงที่ 2 (ปลายแถว HSV)
    }




    def __init__(self):
        self.running = True         # ตัวแปรสถานะเปิด/ปิดการทำงานของระบบคอนโทรลเลอร์
        self.cap = None             # ตัวแปรสำหรับเก็บออบเจกต์ VideoCapture ของ OpenCV




        # --- กำหนดค่าเริ่มต้นให้กับมุมปัจจุบันของเซอร์โวมอเตอร์แต่ละแกน ---
        self.current_base_angle = 0
        self.current_camera_angle = 90  # ล็อกตำแหน่งเริ่มต้นกล้องไว้ตรงกลางที่ 90 องศา
        self.current_lift_angle = self.HOME_LIFT_ANGLE
        self.current_reach_angle = self.HOME_REACH_ANGLE
        self.current_gripper_angle = self.HOME_GRIPPER_ANGLE




        # --- ตั้งค่าระบบส่งข้อมูลงสตรีมภาพและสถานะผ่าน ZeroMQ (ZMQ) ---
        context = zmq.Context()                                      # สร้าง Context ของ ZMQ
        self.gui_socket = context.socket(zmq.PUB)                    # กำหนด Socket เป็นรูปแบบ Publisher (ผู้ส่งข้อมูล)
        self.gui_socket.bind("tcp://*:5555")                         # ผูกพอร์ตการส่งสัญญาณไว้ที่พอร์ต 5555




        self.send_status_to_gui("กำลังเชื่อมต่อกับ Arduino...")
        try:
            self.board = pyfirmata2.Arduino(self.ARDUINO_PORT)       # พยายามเชื่อมต่อกับบอร์ด Arduino ผ่านพอร์ตที่กำหนด
            it = pyfirmata2.util.Iterator(self.board)                # สร้างออบเจกต์ช่วยอ่านข้อมูลจากบอร์ดแบบ Non-blocking
            it.start()                                               # เริ่มต้นการทำงานของ Iterator
            self.send_status_to_gui("เชื่อมต่อ Arduino สำเร็จ")
        except Exception as e:
            self.send_status_to_gui(f"ไม่สามารถเชื่อมต่อ Arduino ได้: {e}")
            self.running = False                                     # ปิดการทำงานถ้าระบบฮาร์ดแวร์ไม่พร้อม
            return




        # --- ลงทะเบียนพินต่างๆ ของ Arduino เพื่อใช้ควบคุมสตรีมสัญญาณแบบ Servo (.s) ---
        self.servo_camera = self.board.get_pin(f'd:{self.PIN_SERVO_CAMERA}:s')
        self.servo_base = self.board.get_pin(f'd:{self.PIN_SERVO_BASE}:s')
        self.servo_lift = self.board.get_pin(f'd:{self.PIN_SERVO_LIFT}:s')
        self.servo_reach = self.board.get_pin(f'd:{self.PIN_SERVO_REACH}:s')
        self.servo_gripper = self.board.get_pin(f'd:{self.PIN_SERVO_GRIPPER}:s')




        # --- สั่งสั่งการมอเตอร์ให้เคลื่อนที่ไปยังท่าเริ่มต้นและหน่วงเวลาให้กลไกเข้าที่ ---
        self.send_status_to_gui("กำลังตั้งค่ามุมเริ่มต้นของ Servo...")
        self.servo_camera.write(self.current_camera_angle)
        self.servo_base.write(self.current_base_angle)
        self.servo_lift.write(self.current_lift_angle)
        self.servo_reach.write(self.current_reach_angle)
        self.servo_gripper.write(self.current_gripper_angle)
        time.sleep(1)                                                # หน่วงเวลา 1 วินาทีรอให้เซอร์โวเข้าตำแหน่ง




        self.send_status_to_gui("ระบบพร้อมทำงาน กด START เพื่อเริ่มภารกิจ")




    def calculate_base_angle(self, target_angle):
        # คำนวณหามุมฐานจริงโดยใช้สูตรเส้นตรง y = mx + c เพื่อปรับค่าที่เบี่ยงเบนทางกลศาสตร์
        base_angle = self.CALIBRATION_INTERCEPT + (self.CALIBRATION_SLOPE * target_angle)
        if target_angle <= 0:
            base_angle += -2        # ชดเชยระยะผิดพลาดเพิ่มเติมอีก 2 องศาหากวัตถุอยู่ฝั่งขวา
        return int(max(0, min(180, base_angle))) # จำกัดค่าผลลัพธ์ให้อยู่ในช่วงความปลอดภัย 0 ถึง 180 องศาเท่านั้น




    def send_status_to_gui(self, status_text):
        if not self.running: return
        # ส่งข้อความสถานะการทำงานไปยังหน้าจอ GUI โดยใช้แท็กหัวข้อ "STATUS" ผ่าน ZMQ
        self.gui_socket.send_multipart([b"STATUS", status_text.encode('utf-8')])
        print(f"STATUS: {status_text}")                              # แสดงผลบนหน้าต่าง Terminal ควบคู่ไปด้วย




    def send_frame_to_gui(self, frame):
        if not self.running: return
        # แปลงข้อมูลรูปภาพ (อนุกรมพิกเซล) ให้กลายเป็นฟอร์แมตบีบอัด .jpg เพื่อลดขนาดแพ็กเก็ตข้อมูล
        _, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        # ส่งข้อมูลไบนารีของภาพไปยังหน้าจอ GUI ด้วยแท็กหัวข้อ "VIDEO" ผ่าน ZMQ
        self.gui_socket.send_multipart([b"VIDEO", buffer.tobytes()])




    def move_servo_smoothly(self, servo_obj, target_angle, current_angle, step=2, speed_delay=0.015):
        target_angle = int(max(0, min(180, target_angle)))           # ตรวจสอบและจำกัดขอบเขตมุมเป้าหมายให้อยู่ในช่วง 0-180
        if target_angle == current_angle: return target_angle        # หากมุมปัจจุบันตรงกับมุมเป้าหมายแล้ว ให้ข้ามฟังก์ชันนี้ไป
       
        # กำหนดทิศทางการหมุน (+1 สำหรับมุมเพิ่มขึ้น และ -1 สำหรับมุมลดลง)
        direction = 1 if target_angle > current_angle else -1
       
        # วนลูปขยับมุมของมอเตอร์ทีละนิด (ตามระยะ step) เพื่อสร้างความนุ่มนวลและลดแรงเหวี่ยงกระชาก
        for angle in range(current_angle + (step * direction), target_angle + direction, step * direction):
            if not self.running: return current_angle               # สั่งตัดการทำงานทันทีหากตัวแปรระบบถูกสั่งปิด
            servo_obj.write(angle)                                   # เขียนค่ามุมสั่งงานไปยังบอร์ด Arduino
            time.sleep(speed_delay)                                  # หน่วงเวลาสั้นๆ เพื่อควบคุมความเร็วการหมุน
           
        servo_obj.write(target_angle)                                # สั่งล็อกองศาที่มุมเป้าหมายสุดท้ายอย่างแม่นยำ
        time.sleep(0.1)                                              # หน่วงเวลาเพื่อให้มอเตอร์หยุดสนิท
        return target_angle                                          # ส่งคืนค่่ามุมปัจจุบันล่าสุดกลับไปเก็บในหน่วยความจำ



    def decrease_brightness(self, frame, value=0):
        if value == 0: return frame.copy()                           # ถ้าค่าลดแสงเป็น 0 ให้ส่งภาพสำเนากลับไปทันที
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)                 # แปลงโหมดสีจาก BGR เป็น HSV เพื่อจัดการความสว่างได้ง่าย
        h, s, v = cv2.split(hsv)                                      # แยกช่องสัญญาณสีออกเป็น 3 แกน Hue, Saturation, Value
        v = np.where(v > value, v - value, 0).astype('uint8')        # ทำการลดค่าระดับความสว่าง (Value) ป้องกันไม่ให้ต่ำกว่า 0
        return cv2.cvtColor(cv2.merge((h, s, v)), cv2.COLOR_HSV2BGR) # รวมช่องสัญญาณสีกลับคืน และแปลงกลับมาเป็นฟอร์แมต BGR




    # --- ฟังก์ชันย่อยสำหรับแรปเปอร์การเคลื่อนที่ของมอเตอร์แต่ละแกนให้เรียกใช้ง่ายขึ้น ---
    def move_base_smoothly_main(self, angle):
        self.send_status_to_gui(f"กำลังหมุนฐานไปที่ {angle}°")
        self.current_base_angle = self.move_servo_smoothly(self.servo_base, angle, self.current_base_angle, step=1, speed_delay=0.004)
       
    def move_lift_smoothly(self, angle):
        self.current_lift_angle = self.move_servo_smoothly(self.servo_lift, angle, self.current_lift_angle)
       
    def move_reach_smoothly(self, angle):
        self.current_reach_angle = self.move_servo_smoothly(self.servo_reach, angle, self.current_reach_angle)
       
    def move_gripper_smoothly(self, angle):
        self.current_gripper_angle = self.move_servo_smoothly(self.servo_gripper, angle, self.current_gripper_angle, speed_delay=0.009)
       
    def move_camera_smoothly(self, angle):
        self.current_camera_angle = self.move_servo_smoothly(self.servo_camera, angle, self.current_camera_angle, speed_delay=0.05)




    def go_to_home_position(self):
        # สั่งเก็บแขนกลเข้าสู่ตำแหน่งปลอดภัย (Home Position) ป้องกันการชนกระแทกวัตถุรอบข้าง
        self.move_gripper_smoothly(self.HOME_GRIPPER_ANGLE)          # หุบตัวคีบก่อน
        self.move_lift_smoothly(self.HOME_LIFT_ANGLE)                # ยกแขนขึ้นสูง
        self.move_reach_smoothly(self.HOME_REACH_ANGLE)              # ดึงแขนกลับเข้ามาด้านใน
        time.sleep(0.4)




    def pickup_sequence_dynamic(self, open_angle):
        # ลำดับขั้นตอนกระบวนการคีบจับวัตถุแบบพลวัต
        self.move_gripper_smoothly(open_angle)                       # กางตัวคีบออกตามพารามิเตอร์มุมที่ส่งเข้ามา
        self.move_reach_smoothly(self.PICKUP_REACH_ANGLE)            # ยืดแขนกลออกไปตามระยะของจุดเป้าหมาย
        time.sleep(0.1)                                              # รอให้แขนยืดนิ่งสนิท
        self.move_lift_smoothly(self.PICKUP_LIFT_ANGLE)              # กดแขนกลลงเพื่อครอบวัตถุ
        time.sleep(0.2)
        self.move_gripper_smoothly(self.GRIPPER_CLOSE_ANGLE)         # สั่งหนีบจับวัตถุให้แน่น
        self.move_lift_smoothly(self.HOME_LIFT_ANGLE)                # ยกแขนวัตถุขึ้นพ้นจากพื้นผิวสนาม
        self.move_reach_smoothly(self.HOME_REACH_ANGLE)              # ดึงตัวแขนกลับเข้าสู่ระยะปลอดภัย
        time.sleep(0.1)




    def drop_sequence(self):
        # ลำดับขั้นตอนกระบวนการวางวัตถุลงในตะกร้า/กล่องรับเป้าหมาย
        self.move_lift_smoothly(self.DROP_LIFT_ANGLE)                # ปรับระดับระดับความสูงให้เหมาะแก่การเท/ปล่อยวัตถุ
        self.move_reach_smoothly(self.DROP_REACH_ANGLE)              # ยืดแขนไปยังทิศทางจุดปล่อยวัตถุ
        time.sleep(0.5)
        self.move_gripper_smoothly(self.GRIPPER_OPEN_ANGLE_WIDE)     # กางตัวคีบกว้างสุดเพื่อปล่อยวัตถุลงกล่อง
        self.move_lift_smoothly(self.HOME_LIFT_ANGLE)                # ยกตัวแขนเปล่ากลับขึ้นมาพ้นขอบตะกร้า
        #self.move_reach_smoothly(self.HOME_REACH_ANGLE)              # หดพับแขนกลับเข้ามาด้านใน
       # self.move_base_smoothly_main(90)                             # หมุนฐานกลับมารอที่จุดศูนย์กลาง 90 องศาเพื่อเตรียมความพร้อม


    # 🛠️ [เพิ่มเข้ามาใหม่] ท่าวางพิเศษสำหรับมุมเฉียง (สีเขียว และ สีแดง) เพื่อหลบไม่ให้ท้องแขนชนขอบมุมแผ่นฐานสีเทา
    def drop_sequence_high_clearance(self):
        # ลำดับขั้นตอนกระบวนการวางวัตถุมุมเฉียง ท่าพิเศษยกสูงและปรับระยะยืดหลบมุมฐานตนเอง
        self.send_status_to_gui("🔄 กำลังวางวัตถุมุมเฉียง (ท่าพิเศษยกสูงหลบฐาน)...")
        self.move_lift_smoothly(self.DROP_LIFT_ANGLE1)                # ปรับระดับระดับความสูงให้เหมาะแก่การเท/ปล่อยวัตถุ
        self.move_reach_smoothly(self.DROP_REACH_ANGLE1)              # ยืดแขนไปยังทิศทางจุดปล่อยวัตถุ
        time.sleep(0.5)
        self.move_gripper_smoothly(self.GRIPPER_OPEN_ANGLE_WIDE)     # กางตัวคีบกว้างสุดเพื่อปล่อยวัตถุลงกล่อง
        self.move_lift_smoothly(self.HOME_LIFT_ANGLE) 
       
       
    def get_color_mask(self, hsv_frame, color_name):
        mask = None
        # คัดกรองและสร้างภาพหน้ากากขาวดำ (Mask) ตามขอบเขตสีที่สนใจ
        if color_name == "Red":
            # กรณีสีแดงต้องคำนวณ 2 ขอบเขต เนื่องจากค่าสีแดงคาบเกี่ยวอยู่ทั้งจุดเริ่มต้นและจุดสิ้นสุดของวงล้อสี HSV
            mask1 = cv2.inRange(hsv_frame, self.COLOR_RANGES["Red1"][0], self.COLOR_RANGES["Red1"][1])
            mask2 = cv2.inRange(hsv_frame, self.COLOR_RANGES["Red2"][0], self.COLOR_RANGES["Red2"][1])
            mask = cv2.bitwise_or(mask1, mask2)                      # นำหน้ากากทั้งสองส่วนมารวมกัน (OR)
        elif color_name in self.COLOR_RANGES:
            # กรณีสีอื่นทั่วไป สามารถดึงขอบเขตสีเดียวมาทำการกรองภาพได้ทันที
            mask = cv2.inRange(hsv_frame, self.COLOR_RANGES[color_name][0], self.COLOR_RANGES[color_name][1])
       
        if mask is not None:
            # ทำกระบวนการชำระล้างสัญญาณรบกวน (Morphology) เพื่อให้ได้กรอบรูปวัตถุที่หนาแน่นชัดเจนขึ้น
            kernel = np.ones((3, 3), np.uint8)                        # สร้างโครงสร้างหน้าต่างตัวกรองขนาด 3x3 พิกเซล
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)     # เปิดภาพ (MORPH_OPEN) เพื่อสลัดจุด Noise ชิ้นเล็กๆ ทิ้งไป
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)    # ปิดภาพ (MORPH_CLOSE) เพื่อเติมเต็มช่องว่างภายในเนื้อวัตถุ
            return mask
        return None




    def scan_fixed_slots(self, target_labels):
        final_missions = []                                          # รายการเก็บคิวภารกิจคีบวัตถุที่สรุปได้ [(องศาสล็อต, ชื่อสี)]




        self.servo_camera.write(90)                                  # มั่นใจว่ามอเตอร์กล้องล็อกมุมศูนย์กลาง 90 องศาตรงเป๊ะ
        self.current_camera_angle = 90




        # เคลียร์ค่าค้างในหน่วยความจำของบัฟเฟอร์วิดีโอ (Camera Buffer Flush) ดึงภาพซ้ำๆ เพื่อให้ได้ภาพสดปัจจุบันที่สุด
        frame = None
        for _ in range(5):
            ret, tmp_frame = self.cap.read()
            if ret: frame = tmp_frame
            time.sleep(0.05)




        if frame is None:
            self.send_status_to_gui("ไม่สามารถดึงภาพจากกล้องได้")
            return []




        dark_frame = self.decrease_brightness(frame, value=0)        # ฟังก์ชันเตรียมดรอปแสงหากเกิดปัญหาแสงสะท้อน (ปัจจุบันตั้งเป็น 0)
        annotated_frame = frame.copy()                               # สำเนาภาพเพื่อใช้วาดเส้นและข้อความอินโฟกราฟิกส่งไปหน้าจอ GUI
       
        detected_objects = []                                        # รายการเก็บวัตถุชั่วคราวที่ผ่านการคัดกรองคุณสมบัติเบื้องต้นแล้ว
        h_img, w_img, _ = frame.shape                                # อ่านขนาด ความสูง (Height) และ ความกว้าง (Width) ของเฟรมภาพ
        center_x = w_img / 2                                         # หาเส้นผ่าศูนย์กลางแกน X ของจอภาพ




        # วนลูปตรวจสอบแยกทีละสีที่ระบบต้องการค้นหา
        for color_label in target_labels:
            hsv = cv2.cvtColor(dark_frame, cv2.COLOR_BGR2HSV)        # แปลงเป็น HSV
            mask = self.get_color_mask(hsv, color_label)             # สกัดเอาหน้ากากส่วนที่มีสีตรงตามเงื่อนไข
            if mask is None: continue




            # ค้นหาเส้นขอบรูปทรงภายนอกของวัตถุ (Contours) จากตัวภาพหน้ากากขาวดำ
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for cnt in contours:
                area = cv2.contourArea(cnt)                          # คำนวณขนาดพื้นที่ภายในเส้นรอบรูป (หน่วยเป็นตารางพิกเซล)
                x, y, w, h = cv2.boundingRect(cnt)                  # ถอดพิกัดกรอบสี่เหลี่ยมรอบวัตถุ (X, Y, กว้าง, สูง)
                aspect_ratio = float(w) / h                          # หาอัตราส่วนสัดส่วนความกว้างต่อความสูงของรูปทรง




                # ตรวจสอบขอบเขตว่าวัตถุตั้งอยู่ชิดหรือบางส่วนหลุดออกนอกขอบจอภาพหรือไม่ (Margin เผื่อระยะ 8 พิกเซล)
                is_touching_edge = (x <= 8 or y <= 8 or (x + w) >= w_img - 8 or (y + h) >= h_img - 8)




                if is_touching_edge:
                    # อัลกอริทึมชดเชยกรณีวัตถุติดขอบจอ: ผ่อนปรนเกณฑ์พื้นที่ลงเหลือ 35% และขยายขอบเขตอัตราส่วนภาพเป็นพิเศษ
                    min_area = self.MIN_AREA_THRESHOLD * 0.35
                    min_aspect, max_aspect = 0.15, 6.0
                else:
                    # กรณีวัตถุตั้งอยู่กลางจอปกติ: ใช้เกณฑ์ตัวเลขมาตรฐานที่เข้มงวดเพื่อป้องกันสัญญานขยะ (Noise)
                    min_area = self.MIN_AREA_THRESHOLD
                    min_aspect, max_aspect = 0.65, 1.35




                # ตรวจสอบว่ารูปทรงดังกล่าวผ่านเกณฑ์การคัดกรองคุณสมบัติทางกายภาพหรือไม่
                if min_area <= area <= self.MAX_AREA_THRESHOLD:
                    if min_aspect <= aspect_ratio <= max_aspect:
                        # บันทึกข้อมูลพิกัดสี่เหลี่ยมและชื่อสีลงในลิสต์เมื่อผ่านเงื่อนไขครบถ้วน
                        detected_objects.append((x, y, w, h, color_label))




        if not detected_objects:
            cv2.putText(annotated_frame, "Fixed Mode: No objects detected", (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
            self.send_frame_to_gui(annotated_frame)                  # ส่งภาพแสดงข้อความไม่พบวัตถุขึ้นจอ GUI
            return []




        # 👑 [หัวใจสำคัญ] จัดเรียงวัตถุทั้งหมดที่พบในเฟรมจาก 'ซ้ายไปขวา' ทันทีโดยอ้างอิงจากค่าน้อยไปมากของพิกัดพิกเซลแกน X
        detected_objects.sort(key=lambda item: item[0])




        # 🛠️ [แก้ไขระบบคำนวณและแมปพิกัดใหม่หมด]
        # คำนวณมุมประมาณการจากพิกเซลเตรียมไว้ก่อนทุกลูก
        estimated_angles_with_data = []
        for obj in detected_objects:
            x, y, w, h, color_label = obj
            x_center = x + w / 2
            # ใช้พารามิเตอร์ CAMERA_FOV ตัวใหม่ที่ปรับสเกลเรียบร้อยแล้ว
            estimated_angle = 90 + (x_center - center_x) * (self.CAMERA_FOV / w_img)
            estimated_angles_with_data.append((estimated_angle, obj))


        # 👑 อัลกอริทึม Global Sequence Matching: หาชุดสล็อตที่มีค่าความผิดพลาดรวมต่ำที่สุด (แก้ทางอาการหลอนข้ามช่อง)
        num_detected = len(detected_objects)
        best_slots_combination = None
        min_total_error = float('inf')


        # วนลูปสุ่มหาความเป็นไปได้ในการจับคู่แบบเรียงลำดับซ้ายไปขวา (เช่น หาเซต 4 สล็อตจาก 5 สล็อตทั้งหมด)
        for slots_combo in itertools.combinations(self.FIXED_SLOTS, num_detected):
            total_error = 0
            for i in range(num_detected):
                # คำนวณระยะห่างระหว่างมุมคำนวณกับมุมสล็อตจริงในลำดับเดียวกัน
                total_error += abs(estimated_angles_with_data[i][0] - slots_combo[i])
           
            if total_error < min_total_error:
                min_total_error = total_error
                best_slots_combination = slots_combo


        # นำชุดสล็อตภาพรวมที่ดีที่สุดที่คำนวณได้มาผูกภารกิจและวาดอินโฟกราฟิกบนจอ GUI
        for i in range(num_detected):
            closest_slot = best_slots_combination[i]
            est_angle, (x, y, w, h, color_label) = estimated_angles_with_data[i]
           
            final_missions.append((closest_slot, color_label))   # จัดคิวเข้าสู่แผนภารกิจการเคลื่อนที่
           
            # วาดสี่เหลี่ยมล้อมรอบและพิมพ์ป้ายระบุลำดับคิว ชื่อสี และหมายเลขช่องสล็อตลงบนเฟรมภาพภาพ
            cv2.rectangle(annotated_frame, (x, y), (x + w, y + h), (0, 255, 0), 3)
            cv2.putText(annotated_frame, f"Queue {len(final_missions)}: {color_label} (Slot {closest_slot})",
                        (x, y - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)




        cv2.putText(annotated_frame, f"Locked 90 deg - Global Sequence Sorted", (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2)
        self.send_frame_to_gui(annotated_frame)                      # สตรีมภาพผลลัพธ์การจัดคิวขึ้นไปแสดงบน GUI




        return final_missions                                        # ส่งคืนลำดับคิวภารกิจคัดแยกกลับไปทำงานต่อ




    def execute_pickup_and_drop(self, missions, picked_slots, drop_angles_mapping):
        # ฟังก์ชันสั่งงานลูปกลไกคีบและปล่อยวัตถุตามแถวคิวภารกิจที่ได้รับมา
        for slot_angle, obj_color in missions:
            if not self.running: break                               # หยุดวงรอบภารกิจทันทีถ้าผู้ใช้กดสั่งปิดโปรแกรม
           
            # เช็กความปลอดภัยซ้ำ ป้องกันความซ้ำซ้อนโดยอ้างอิงจากตำแหน่ง "ช่องสล็อต (slot_angle)" แทนเฉดสี
            if slot_angle in picked_slots:
                self.send_status_to_gui(f"⏭️ ข้ามช่อง {slot_angle}° เนื่องจากเคยคีบวัตถุในช่องนี้ไปแล้ว")
                continue
               
            self.send_status_to_gui(f"📦 ลำดับถัดไป: คีบ {obj_color} ที่พิกัดช่อง {slot_angle}°")
               
            base_angle = self.calculate_base_angle(slot_angle)       # คำนวณมุมปรับแก้สำหรับสั่งหมุนมอเตอร์ฐานแขนกล
            self.move_base_smoothly_main(base_angle)                 # หมุนมอเตอร์ฐานไปตรงตำแหน่งเป้าหมายอย่างสมูท
               
            # ปรับพฤติกรรมการกางคีบตามทิศทางเพื่อความคล่องตัวทางสรีระของกลไกแขนกล
            if base_angle <= 90:
                self.pickup_sequence_dynamic(self.GRIPPER_OPEN_ANGLE_NORMAL) # ใช้ระยะกางปกติหากอยู่ทางฝั่งขวา
            else:
                self.pickup_sequence_dynamic(self.GRIPPER_OPEN_ANGLE_WIDE)   # ใช้ระยะกางแบบกว้างหากอยู่ทางฝั่งซ้าย
               
            # ค้นหามุมตะกร้าเป้าหมายปลายทางที่ผูกไว้กับวัตถุสีนั้นๆ หากไม่มีในระบบให้กำหนดค่าดรอปมาตรฐานที่ 90 องศา
            drop_base_angle = drop_angles_mapping.get(obj_color, 90)
            self.move_base_smoothly_main(drop_base_angle)            # หมุนแขนกลนำวัตถุที่หนีบอยู่ไปจ่อที่ตะกร้าสีปลายทาง
            
            # 🛠️ [แก้ไข] แยกเงื่อนไขการทำงาน: ถ้าเป็นสีเขียว หรือ สีแดง ให้รันการทำงานแบบยกสูงเพื่อหลบมุมเฉียงของแผ่นฐานพลาสติกสีเทา
            if obj_color in ["Green", "Red"]:
                self.drop_sequence_high_clearance()                  # เรียกฟังก์ชันใหม่ยกแขนระดับพิเศษหลบขอบฐานสี่เหลี่ยม
            else:
                self.drop_sequence()                                 # สีเหลืองกับน้ำเงิน ไม่มีปัญหาติดฐาน ให้ใช้วิธีวางแบบเดิม
           
            picked_slots.add(slot_angle)                             # บันทึกสถานะว่าตำแหน่ง "ช่องนี้" ได้รับการคัดแยกเสร็จสิ้นแล้ว (เพื่อรองรับสีซ้ำคนละช่อง)
            
            # 💡 [แก้ไขลดเวลา] ย้ายคำสั่ง self.go_to_home_position() ออกจากในลูปย่อย เพื่อไม่ให้แขนกลต้องเสียเวลาพับเก็บทุกครั้งที่คีบเสร็จแต่ละลูก
            # ส่งผลให้แขนกลสามารถเหวี่ยงจากจุดวางสีปัจจุบันไปหาช่องสอยลูกถัดไปได้ทันที!
            
        # 🏁 [แก้ไขเพิ่มความเร็ว] เมื่อรันภารกิจคัดแยกครบถ้วนทุกชิ้นในรอบคิวนั้นๆ แล้ว ค่อยสั่งกลับท่าเตรียมพร้อม (Home) สรุปครั้งเดียวที่ท้ายสุดอย่างปลอดภัย
        self.go_to_home_position()




    def run_main_sequence(self):
        try:
            if not self.running: return




            self.send_status_to_gui("กำลังเปิด Webcam...")
            # พยายามเปิดสตรีมกล้องเว็บแคมผ่านฟังก์ชัน DirectShow API ของ Windows ก่อนเพื่อเปิดกล้องได้อย่างรวดเร็ว
            self.cap = cv2.VideoCapture(self.WEBCAM_INDEX, cv2.CAP_DSHOW)
            if not self.cap or not self.cap.isOpened():
                self.cap = cv2.VideoCapture(self.WEBCAM_INDEX)       # หากไม่สำเร็จ ให้ถอยกลับมาใช้ระบบเปิดกล้องฟอลแบคแบบมาตรฐาน
                if not self.cap or not self.cap.isOpened():
                    self.send_status_to_gui("ไม่สามารถเปิด Webcam ได้")
                    return
           
            time.sleep(0.5)                                          # รอให้ระบบของฮาร์ดแวร์กล้องรับค่าแสงเสถียร
            self.go_to_home_position()                               # สั่งแขนกลตั้งท่าเริ่มต้นเพื่อเตรียมพร้อมรับคำสั่ง




            all_colors = ["Red", "Green", "Blue", "Yellow"]           # นิยามรายการเฉดสีทั้งหมดที่มีในโจทย์ภารกิจ
            picked_slots = set()                                     # โครงสร้างจัดเก็บสถานะสล็อตที่แยกเสร็จแล้ว (เปลี่ยนจากเก็บสีเป็นเก็บสล็อต เพื่อรองรับสีซ้ำ)
            drop_angles_mapping = {"Blue": 180, "Red": 168, "Green": 23, "Yellow": 0} # แผนผังระบุมุมกล่องรับแยกสีแต่ละประเภท




            self.send_status_to_gui("กำลังเคลื่อนกล้องล็อกพิกัดที่ 90°...")
            self.move_camera_smoothly(90)                            # คอนเฟิร์มให้มุมกล้องนิ่งตรงกลาง 90 องศา
            time.sleep(0.5)




            # 🔄 ------------------ กระบวนการทำงานรอบที่ 1 (Main Scan) ------------------
            self.send_status_to_gui("--- เริ่มตรวจสอบวัตถุรอบที่ 1 ---")
            valid_missions_r1 = self.scan_fixed_slots(all_colors)    # สั่งประมวลผลภาพจากมุมล็อกค้นหาวัตถุทุกชิ้นจากซ้ายไปขวา




            if valid_missions_r1:
                # เริ่มทำงานลูปย่อยการคีบและไปหย่อนทิ้งตามแผนภาพคิวรอบที่ 1
                self.execute_pickup_and_drop(valid_missions_r1, picked_slots, drop_angles_mapping)
            else:
                self.send_status_to_gui("รอบแรกไม่พบวัตถุใดๆ")




            # 🔄 ------------------ กระบวนการทำงานรอบที่ 2 (Double Check & เก็บตก) ------------------
            if not self.running: return




            # ตรวจสอบว่าในรอบแรก สามารถตรวจเจอและคีบวัตถุสำเร็จครบ 4 จาก 5 ตำแหน่งแล้วหรือไม่
            if len(picked_slots) >= 4:
                self.send_status_to_gui("🎉 ยอดเยี่ยม! พบและคีบวัตถุครบ 4 ตำแหน่งที่สุ่มมาแล้ว ไม่ต้องสแกนรอบสองซ้ำ")
            else:
                # หากเจอไม่ถึง 4 ตำแหน่งในรอบแรก ให้ทำการสแกนรอบสองเพื่อดักเก็บตกวัตถุในช่องที่เหลือ
                self.send_status_to_gui(f"⚠️ ยังไม่ครบ (คีบได้ {len(picked_slots)}/4 ช่อง) -> สแกนรอบสองดักเก็บตก (สแกนหาทุกสีซ้ำ)")
                valid_missions_r2 = self.scan_fixed_slots(all_colors) # ส่งสีทั้งหมดเข้าไปหาซ้ำอีกครั้ง (ระบบคีบจะข้ามช่องที่ได้ไปแล้วให้อัตโนมัติ)




                if valid_missions_r2:
                    # ปฏิบัติภารกิจคีบ-ปล่อยตามรายการที่เก็บตกเจอเพิ่มในรอบที่ 2
                    self.execute_pickup_and_drop(valid_missions_r2, picked_slots, drop_angles_mapping)
                else:
                    self.send_status_to_gui("❌ รอบที่ 2 ไม่พบวัตถุเพิ่มเติม ทำงานเท่าที่หาเจอเรียบร้อย")




            if not self.running: return
            self.send_status_to_gui("ภารกิจเสร็จสมบูรณ์เรียบร้อย!")




        finally:
            # บล็อกคำสั่งทำความสะอาดทรัพยากรระบบ (Cleanup) จะทำงานเสมอแม้โปรแกรมจะทำงานผ่านไปได้ดีหรือเกิดเออร์เรอร์ขึ้นก็ตาม
            if self.cap and self.cap.isOpened():
                self.cap.release()                                   # ทำการปลดปล่อยสิทธิ์การเข้าถึงกล้องเว็บแคมคืนให้ระบบปฏิบัติการ
                self.cap = None




# ==============================================================================
# คลาส RobotWorker: แบ็กกราวด์เทรด (Background Thread) สำหรับรันตรรกะแขนกลไม่ให้หน่วงหน้าจอหลัก
# ==============================================================================
class RobotWorker(QThread):
    def __init__(self):
        super().__init__()
        self.controller = None       # ตัวแปรอ้างอิงถึงออบเจกต์ RobotController ที่จะไปสร้างขึ้นใน Thread ใหม่
        self._is_running = True      # ตัวแปรสถานะรันหลูปเฝ้าสังเกตการณ์ทำงานหลักของตัว Thread เอง
        self._execute_sequence = False # ตัวแปรแฟล็ก (Flag) สัญญาณไฟเขียวสั่งให้รันชุดลูปภารกิจคีบแยกสี




    def run(self):
        # ส่วนกระบวนการที่จะถูกแยกไปรันทำงานอยู่บนเทรดเบื้องหลังแยกขาดจากเทรดหน้าจอหลัก (Main GUI Thread)
        self.controller = RobotController()                         # สร้างตัวควบคุมระบบประมวลผลและฮาร์ดแวร์
        if not self.controller.running: return                       # ยกเลิกหลูปการทำงานหากการเชื่อมต่อ Arduino ล้มเหลว
        while self._is_running:
            if self._execute_sequence:                               # ตรวจสอบสถานะว่าปุ่มหน้าจอมีการเปิดคำสั่งงานเข้ามาหรือไม่
                self.controller.run_main_sequence()                  # รันลำดับฟังก์ชันงานหลัก (ประมวลผลภาพ -> คีบ -> ปล่อย)
                self._execute_sequence = False                       # เมื่อสิ้นสุดกระบวนการให้เคลียร์สถานะแฟล็กกลับเป็นเท็จ
                self.controller.send_status_to_gui("ภารกิจเสร็จสิ้น! ระบบพร้อมสำหรับงานต่อไป")
            else:
                self.msleep(100)                                     # หากไม่มีงานเข้ามา ให้สลีปหลูปเทรดไว้ 100 มิลลิวินาที เพื่อลดการใช้ CPU




    def start_mission(self):
        # ฟังก์ชันสาธารณะสำหรับให้หน้าจอ GUI เรียกสั่งสับสวิตช์แฟล็กเริ่มเปิดฉากภารกิจแขนกล
        if self.controller and self.controller.running:
            self._execute_sequence = True




    def stop_worker(self):
        # ฟังก์ชันสั่งหยุดและเตรียมทำลาย Background เทรดตัวนี้ทิ้งอย่างปลอดภัย
        self._is_running = False                                     # ปิดสวิตช์หลูปในเทรด
        if self.controller: self.controller.running = False         # สั่งให้ตัวแปรฝั่งระบบคอนโทรลเลอร์หยุดกระบวนการเคลื่อนที่ย่อยทันที




# ==============================================================================
# คลาส MainWindow: จัดการรูปแบบเลย์เอาต์ ส่วนติดต่อผู้ใช้งาน (User Interface) ผ่าน PyQt6
# ==============================================================================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ระบบควบคุมแขนกลคัดแยกตามลำดับพิกัดซ้ายไปขวา (กล้องคงที่)") # กำหนดข้อความไตเติลบาร์ของหน้าต่างโปรแกรม
        self.setGeometry(100, 100, 800, 600)                        # ตั้งพิกัดจุดเริ่มต้นเปิดหน้าจอ และกำหนดความกว้าง 800 x สูง 600 พิกเซล




        # --- ส่วนประกอบ: ป้ายชื่อสำหรับแสดงผลสตรีมวิดีโอจากกล้อง ---
        self.video_label = QLabel("กด START MISSION เพื่อเริ่มการทำงานและเปิดกล้อง")
        self.video_label.setAlignment(Qt.AlignmentFlag.AlignCenter)  # ปรับให้ข้อความ/รูปภาพ อยู่ตรงกึ่งกลางของกรอบคอมโพเนนต์
        self.video_label.setFixedSize(640, 480)                      # ล็อกขนาดกล่องแสดงวิดีโอไว้ที่ขนาดความสม่ำเสมอมาตรฐาน 640x480 พิกเซล
        self.video_label.setStyleSheet("background-color: black; color: white; font-size: 18px;") # ตกแต่งสีพื้นหลังดำ ตัวอักษรขาว




        # --- ส่วนประกอบ: ป้ายข้อความรายงานสถานะปัจจุบันของระบบออโตเมชัน ---
        self.status_label = QLabel("สถานะ: กำลังเริ่มต้น...")
        self.status_label.setStyleSheet("font-size: 16px; font-weight: bold; color: #333;") # จัดการฟอนต์หนาและปรับแต่งสีข้อความเข้ม




        # --- ส่วนประกอบ: ปุ่มกดสั่งเปิดระบบปฏิบัติการแบบคลิกเดียว ---
        self.start_button = QPushButton("START MISSION")
        self.start_button.setStyleSheet("background-color: #4CAF50; color: white; font-size: 18px; padding: 10px;") # ปุ่มไอคอนสีเขียว




        # --- การจัดวางองค์ประกอบบนหน้าต่างอินเทอร์เฟซ (Layout Management) ---
        central_widget = QWidget()                                   # สร้างวิดเจ็ตหลักเป็นแกนกลางรองรับ Layout
        main_layout = QVBoxLayout(central_widget)                    # จัดรูปแบบเลย์เอาต์แนวตั้ง (Vertical Layout) เป็นหลัก
        button_layout = QHBoxLayout()                                # สร้างเลย์เอาต์แนวนอน (Horizontal Layout) สำหรับจัดกลุ่มปุ่มกด
       
        button_layout.addWidget(self.start_button)                   # นำปุ่มสตาร์ทใส่ลงเลย์เอาต์แนวนอน
        main_layout.addWidget(self.video_label, alignment=Qt.AlignmentFlag.AlignCenter) # นำหน้าจอกล้องวางด้านบน
        main_layout.addWidget(self.status_label, alignment=Qt.AlignmentFlag.AlignCenter) # นำป้ายข้อความสถานะวางตำแหน่งกลาง
        main_layout.addLayout(button_layout)                         # เสียบเลย์เอาต์กลุ่มปุ่มต่อท้ายด้านล่างสุด
        self.setCentralWidget(central_widget)                        # ติดตั้งวิดเจ็ตแกนกลางเข้ากับหน้าต่างหลักของ Windows




        # --- ตั้งค่าส่วนรับข้อมูลสตรีมสัญญาณผ่านเครือข่ายภายในจาก ZeroMQ (ZMQ Subscriber) ---
        self.context = zmq.Context()
        self.socket = self.context.socket(zmq.SUB)                   # เปิดท่อรับข้อมูลชนิด Subscriber
        self.socket.connect("tcp://localhost:5555")                  # เชื่อมต่อไปยังจุดบริการพอร์ตภายในคอมพิวเตอร์ตนเอง (localhost)
        self.socket.setsockopt(zmq.SUBSCRIBE, b"VIDEO")               # ลงทะเบียนสมัครรับฟีดข้อมูลหมวดหมู่สตรีมภาพภาพวิดีโอ
        self.socket.setsockopt(zmq.SUBSCRIBE, b"STATUS")              # ลงทะเบียนสมัครรับฟีดข้อมูลหมวดหมู่ข้อความสรุปสถานะ




        # --- สร้างระบบนาฬิกาไทม์เมอร์ของ PyQt เพื่อสแกนดึงข้อมูลภาพจากท่อ ZMQ ทุกๆ เสี้ยววินาที ---
        self.zmq_timer = QTimer(self)
        self.zmq_timer.timeout.connect(self.update_from_zmq)         # ผูกฟังก์ชันเรียกใช้อัตโนมัติเมื่อครบกำหนดรอบเวลา
        self.zmq_timer.start(33)                                     # สั่งเริ่มนับถอยหลังทำงานวนลูปทุกๆ 33 มิลลิวินาที (เทียบเท่าความเร็วเฟรทเรต ~30 FPS)




        # --- เริ่มระบบเทรดแบ็กกราวด์ RobotWorker ขนานควบคู่ไปพร้อมกัน ---
        self.robot_worker = RobotWorker()
        self.start_button.clicked.connect(self.start_mission_clicked) # ผูกเหตุการณ์คลิกเมาส์เข้ากับฟังก์ชันจัดการปุ่มกด
        self.robot_worker.start()                                    # สั่งเปิดสวิตช์เทรดให้ระบบรันรอรับแฟล็ก




    def start_mission_clicked(self):
        # ฟังก์ชันเปลี่ยนสภาพความสวยงามหน้าจอเมื่อผู้ใช้งานทำการกดปุ่มสตาร์ตภารกิจสำเร็จ
        self.status_label.setText("สถานะ: ได้รับคำสั่ง! กำลังเริ่มภารกิจ...")
        self.start_button.setEnabled(False)                          # ปิดการใช้งานปุ่มชั่วคราว ป้องกันผู้ใช้เผลอกดซ้ำระหว่างที่แขนกำลังขยับ
        self.start_button.setText("MISSION IN PROGRESS...")          # เปลี่ยนข้อความป้ายปุ่มเตือนว่าระบบกำลังง่วนอยู่กับงาน
        self.start_button.setStyleSheet("background-color: #E0A800; color: white; font-size: 18px; padding: 10px;") # เปลี่ยนสีปุ่มเป็นส้มอำพัน
        self.robot_worker.start_mission()                            # สับสวิตช์ส่งสัญญาณไฟเขียวให้เบื้องหลังเริ่มกระบวนการสแกนทันที




    def update_from_zmq(self):
        try:
            # ดักรับข้อมูลจากท่อส่งข้าม Thread แบบไม่บล็อกหน้าจอ (NOBLOCK แฟล็ก เพื่อป้องกันไม่ให้ GUI เกิดอาการค้างหมุนติ้ว)
            topic, data = self.socket.recv_multipart(flags=zmq.NOBLOCK)
           
            if topic == b"VIDEO":
                # แปลงข้อมูลไบต์ไบนารีที่รับมาจาก ZMQ กลับคืนสู่รูปโครงสร้างอาร์เรย์ของ NumPy
                np_arr = np.frombuffer(data, np.uint8)
                frame = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)       # ถอดรหัสอาร์เรย์ออกมาเป็นรูปภาพ BGR โหมดของ OpenCV
                if frame is None: return
               
                # แปลงฟอร์แทตภาพสีจากรูปแบบ BGR (OpenCV มาตรฐาน) ไปเป็นรูป RGB เพื่อให้แสดงผลสอดคล้องกับมาตรฐานการวาดภาพบนคอมพิวเตอร์ทั่วไป
                rgb_image = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                h, w, ch = rgb_image.shape                            # อ่านสเปก มิติรูป ความสูง, ความกว้าง, จำนวนแชนเนลสี
               
                # สร้างวัตถุรูปภาพ QImage ของคลาส PyQt ให้ชี้ไปยังพิกัดพอยน์เตอร์ข้อมูล RGB ดังกล่าว
                qt_image = QImage(rgb_image.data, w, h, ch * w, QImage.Format.Format_RGB888)
                # แปลงร่าง QImage ไปเป็นรูปภาพ QPixmap เพื่อความรวดเร็วในการเรนเดอร์ และสั่งย่อ/ขยายสเกลรูปภาพให้ฟิตเข้าพอดีขนาดกล่องดำ 640x480 พิเซล
                self.video_label.setPixmap(QPixmap.fromImage(qt_image).scaled(640, 480, Qt.AspectRatioMode.KeepAspectRatio))
               
            elif topic == b"STATUS":
                # ถอดรหัสชุดข้อความไบนารีข้อมูลสตรีมกลับมาเป็นข้อความสตริงภาษาไทยตัวอักษรปกติด้วย UTF-8
                status_text = data.decode('utf-8')
                self.status_label.setText(f"สถานะ: {status_text}")   # พิมพ์อัปเดตข้อความรายงานสถานะปัจจุบันทันทีบนตัวป้ายวิดเจ็ต
               
                # หากตรวจเจอคีย์เวิร์ดบ่งชี้ว่างานคีบคัดแยกชิ้นวัตถุทั้งหมดเสร็จสิ้นแล้ว ให้คืนสภาพสิทธิ์ปุ่มกดให้กลับมาคลิกงานชิ้นใหม่ได้อีกครั้ง
                if "ภารกิจเสร็จสิ้น" in status_text or "ระบบพร้อม" in status_text:
                    self.start_button.setEnabled(True)               # เปิดให้ปุ่มใช้งานได้ตามปกติ
                    self.start_button.setText("START MISSION")       # รีเซ็ตข้อความป้ายบนปุ่มกด
                    self.start_button.setStyleSheet("background-color: #4CAF50; color: white; font-size: 18px; padding: 10px;") # คืนปุ่มรูปสีเขียวเด่นชัด
        except zmq.Again:
            pass                                                     # บล็อก Exception นี้จะเด้งขึนมาเมื่อไม่มีข้อมูลแพ็กเก็ตใหม่เข้ามาในท่อส่ง ให้ข้ามไปรอลูปถัดไปได้เลย


    def closeEvent(self, event):
        # ฟังก์ชันคอยดักฟังเหตุการณ์เมื่อยูสเซอร์ทำการกดปุ่มกากบาท [X] เพื่อสั่งปิดโปรแกรมหลักจากตัววินโดว์
        self.robot_worker.stop_worker()                             # ส่งข้อความสั่งสัญญาณเบรกแก่เบื้องหลังให้ยุติทุกสิ่งอย่างปลอดภัย
        self.robot_worker.wait(5000)                                 # สั่งรอให้กระบวนการย่อยของระบบเทรดปิดตัวเคลียร์หน่วยความจำเสร็จสิ้นภายในช่วงลิมิตเวลา 5 วินาที
        self.zmq_timer.stop()                                        # ดับไทม์เมอร์ตัววนลูปรับภาพทิ้ง
        self.socket.close()                                          # ปิดช่องท่อทางการเชื่อมต่อของตัว Socketย่อย
        self.context.term()                                          # ปลดทำลายออบเจกต์แกนกลางของตัว ZMQ ทิ้งจากแรมคอมพิวเตอร์
        event.accept()                                               # อนุญาตให้ระบบหน้าต่างหลักของ Windows ปิดตัวลงตัวสคริปต์ได้อย่างสมบูรณ์




# ==============================================================================
# จุดทางเข้าหลักของโปรแกรม (Main Entry Point)
# ==============================================================================
if __name__ == "__main__":
    freeze_support()                                                 # คำสั่งซัพพอร์ตระบบความปลอดภัยสำหรับการคอมไพล์โปรแกรมเป็นไฟล์เดี่ยว .exe (Multiprocessing Protection)
    app = QApplication(sys.argv)                                     # สตาร์ตเปิดสร้างระบบแอปพลิเคชันพื้นหลังของสตรีม PyQt6
    window = MainWindow()                                            # อินสแตนซ์สร้างหน้าต่างฟรอนต์เอนด์อินเทอร์เฟซหลักขึ้นมา
    window.show()                                                    # สั่งส่งสตรีมวาดภาพเปิดแสดงผลหน้าต่างโปรแกรมขึ้นสู่จอเดสก์ท็อป
    sys.exit(app.exec())                                             # สั่งควบคุมลูปพาสเวิร์ดแอปพลิเคชันค้างไว้จนกว่าจะกดปิดหน้าต่างโปรแกรมลงไป