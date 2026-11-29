"""Pipeline kamera per frame: baca kamera, deteksi YOLO, baca sisi balok, tracker rotasi,
cek jawaban level, landmark tangan (MediaPipe), preview, dan FPS.

Dipakai sebagai mixin oleh TimeIn. Mengandalkan atribut TimeIn antara lain: cap, yolo_thread,
latest_detections, rotation_tracker, check_dialog, check_tracker, mp_hands_detector, hand_points,
game_started, current_question, current_variant, camera, video_frame_1, button_0, serta method
_on_level_solved.
"""
import math
import time

import cv2
import numpy as np
from PIL import Image, ImageTk

from assets import load_face_overlays
from block_layout import blocks_form_square, quadrant_order
from camera_settings import camera_settings, apply_camera_settings
from config import HIDE_CAMERA, LEVEL_COUNT, LEVEL_ANSWERS
from rotation_tracker import FACE_STATE_MAP

FACE_OVERLAYS = load_face_overlays()      # label sisi balok di preview kamera

# MediaPipe Hands bersifat opsional: tanpa MediaPipe, deteksi angkat balok terbatas.
try:
    import mediapipe as mp
except Exception as e:
    mp = None
    print(f">>> MediaPipe import failed: {e}. Hand landmark detection disabled.")

mp_drawing = None
mp_hands = None
landmark_style = None
connection_style = None

if mp is not None:
    try:
        mp_solutions = getattr(mp, "solutions", None)
        if mp_solutions is None:
            from mediapipe.python import solutions as mp_solutions
        mp_drawing = mp_solutions.drawing_utils
        mp_hands = mp_solutions.hands
        landmark_style = mp_drawing.DrawingSpec(color=(0,0,255), thickness=3, circle_radius=3)
        connection_style = mp_drawing.DrawingSpec(color=(0,0,255), thickness=4)
    except Exception as e:
        print(f">>> MediaPipe 'solutions' API unavailable: {e}. Hand landmark detection disabled.")


class CameraPipelineMixin:
    # code for video streaming
    def streaming(self):

        if self.game_started:
            self.button_0._state = "disabled"

        ret, frame = self.cap.read()
        if not ret:
            print("Failed to read frame from camera")
            self.after(100, self.streaming)
            return
            
        frame = apply_camera_settings(frame)
        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        
        detections = self._poll_yolo(frame)  # YOLO
        track_input, box_num, box_face, box_design, box_distance, pos_x, pos_y = self._scan_blocks(frame, detections)
        self._update_trackers(frame, track_input)  # Update trackers with new detections
        self._check_level(frame, box_design, box_distance, pos_x, pos_y)  # Check if the current level is solved
        self._process_hands(frame)  # Process hand landmarks using MediaPipe Hands
        self.cam_preview_frame = frame

        if self._render_preview(frame):
            return
        self._update_fps() 
        self.after(10, self.streaming)
        
    def _scan_blocks(self, frame, detections):
        # Frame threshold 
        imgBlur = cv2.GaussianBlur(frame, (7,7), 1)
        imgGray = cv2.cvtColor(imgBlur, cv2.COLOR_RGB2GRAY)
        ret, imgThres = cv2.threshold(imgGray, 175, 255, cv2.THRESH_BINARY) 
                
        box_num = 0
        box_face = 0
        box_design = []
        box_distance = []
        
        track_input = []   # (cx, cy, face_state, x1, y1, x2, y2, conf) untuk rotation tracker
        #avg_confidence = []
        
        pos_x = []
        pos_y = []
        
        for x1, y1, x2, y2, conf_pred, cls_id, cls in detections:
        
            if conf_pred > camera_settings["conf"]:
        
                #avg_confidence.append( round(conf_pred,2) )
        
                center_x = int ((x1+x2)/2)
                center_y = int ((y1+y2)/2)
                x1 = int(x1)
                x2 = int(x2)
                y1 = int(y1)
                y2 = int(y2)
                w = int (x2-x1)
                h = int (y2-y1)
        
                box_distance.append( int (math.sqrt( pow(center_x, 2) + pow(center_y, 2) )) )
                #print(center_x, center_y)
        
                pos_x.append( int (center_x) )
                pos_y.append( int (center_y) )
                        
                # Optimize: check bounds before resize to avoid errors
                if y1 >= 0 and y2 <= imgThres.shape[0] and x1 >= 0 and x2 <= imgThres.shape[1] and (y2-y1) > 0 and (x2-x1) > 0:
                    dim = (100, 100)
                    imgBox = cv2.resize(imgThres[y1:y2, x1:x2], dim, interpolation = cv2.INTER_AREA)
                else:
                    # Skip invalid box
                    continue
                #cv2.imshow("Box_"+str(box_num), imgBox)
                        
                box_class = [ imgBox[50,25], imgBox[75,50], imgBox[50,75], imgBox[25,50] ]
                face = FACE_STATE_MAP.get(tuple(int(v) for v in box_class), 0)
                track_input.append((center_x, center_y, FACE_STATE_MAP.get(tuple(int(v) for v in box_class), 0), x1, y1, x2, y2, float(conf_pred)))
        
                if face:
                    box_face = face
                    box_design.append(face)     
                        
                cv2.rectangle(frame, (x1,y1), (x1+w, y1+h), (0, 255, 0), 2)
        
                box_num = box_num + 1
                roi_label = frame[y1:y1+50, x1:x1+50]
        
                if box_face in FACE_OVERLAYS:
                    mask, face_img = FACE_OVERLAYS[box_face]
                    try:
                        roi_label[np.where(mask)] = 0
                        roi_label += face_img
                    except IndexError:
                        pass
                    
        return track_input, box_num, box_face, box_design, box_distance, pos_x, pos_y
    
    def _update_trackers(self, frame, track_input):
        self.cam_stats = (len(track_input), sum(1 for o in track_input if o[2] != 0))
        self.cam_blocks = track_input
        
        # Setelan deteksi dari dialog Detection Check berlaku langsung
        self.rotation_tracker.stable_frames = camera_settings["stable_frames"]
        self.rotation_tracker.lift_area_ratio = camera_settings["lift_ratio"]
        if not self.game_started and self.check_dialog is not None and self.check_tracker is not None:
            self.check_tracker.stable_frames = camera_settings["stable_frames"]
            self.check_tracker.lift_area_ratio = camera_settings["lift_ratio"]
            self.check_tracker.update(0, track_input, self.hand_points, self.mp_hands_detector is not None)
        
        # Hitung rotasi / flip / pengangkatan balok (hanya saat tes berjalan)
        if self.game_started and 1 <= self.current_question <= LEVEL_COUNT:
            self.rotation_tracker.update(self.current_question, track_input, self.hand_points, self.mp_hands_detector is not None)

    def _check_level(self, frame, box_design, box_distance, pos_x, pos_y):
        if len(box_design) == 4 and len(box_distance) == 4:
        
            # Draw lines connecting boxes (optimized with polylines)
            pts = np.array([
                [pos_x[0], pos_y[0]],
                [pos_x[1], pos_y[1]],
                [pos_x[2], pos_y[2]],
                [pos_x[3], pos_y[3]]
                ], np.int32)
            # Draw all connecting lines at once
            for i in range(4):
                for j in range(i+1, 4):
                    cv2.line(frame, tuple(pts[i]), tuple(pts[j]), (0, 0, 0), 2)
        
            points = list(zip(pos_x, pos_y))
            if blocks_form_square(points):
                # urutkan desain balok ke kuadran (kiri atas, kiri bawah, kanan atas, kanan bawah)
                box_design_sort = [box_design[i] for i in quadrant_order(points)]
                current_answer = LEVEL_ANSWERS.get(self.current_variant, []) if self.game_started else []
                if (self.game_started and 1 <= self.current_question <= LEVEL_COUNT
                        and box_design_sort == current_answer):
                    self._on_level_solved(self.current_question)

    def _poll_yolo(self, frame):
        # Make detections using background thread (non-blocking)
        self.frame_count += 1
                
         # Only submit frame to YOLO every N frames to reduce load
        if self.frame_count % (self.yolo_skip_frames + 1) == 0:
            if self.yolo_thread.frame_queue.empty():  # Only if queue is empty
                try:
                    frame_for_yolo = np.array(frame, copy=True)
                    self.yolo_thread.frame_queue.put_nowait(frame_for_yolo)
                except:
                    pass  # Queue full, skip this frame
                
        # Get latest detection results if available (non-blocking)
        if not self.yolo_thread.result_queue.empty():
            try:
                self.latest_detections = self.yolo_thread.result_queue.get_nowait()
            except:
                pass
                
        # Use latest detections (may be from previous frame, but that's OK)
        return self.latest_detections

    def _process_hands(self, frame):
        # Use persistent MediaPipe Hands instance (not recreated every frame)
        # Skip MediaPipe on same frames as YOLO to reduce load
        if self.mp_hands_detector is not None and self.frame_count % (self.mediapipe_skip_frames + 1) == 0:
            # frame_rgb already in RGB format, no need to convert
            hand_result = self.mp_hands_detector.process(frame)
        
            if hand_result and hand_result.multi_hand_landmarks:
                fh, fw = frame.shape[:2]
                self.hand_points = [(lm.x * fw, lm.y * fh)
                                    for hl in hand_result.multi_hand_landmarks for lm in hl.landmark]
                for hand_landmarks in hand_result.multi_hand_landmarks:
                    mp_drawing.draw_landmarks(frame, hand_landmarks, mp_hands.HAND_CONNECTIONS, landmark_style, connection_style)
            else:
                self.hand_points = []

    def _render_preview(self, frame):
        if not HIDE_CAMERA and self.camera is not None and not self.game_started:
            # Convert frame to ImageTk format
            # img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            img = Image.fromarray(frame)
                    
            # Calculate aspect ratio
            frame_height, frame_width = frame.shape[:2]
            container_width = self.video_frame_1.winfo_width()
            container_height = self.video_frame_1.winfo_height()
            # Guard: jika widget belum siap (ukuran masih 1 atau 0), skip resize kali ini
            if container_width <= 1 or container_height <= 1:
                ImgTks = ImageTk.PhotoImage(image=img)
                self.camera.imgtk = ImgTks
                self.camera.configure(image=ImgTks)
                self.after(10, self.streaming)
                return True
                    
            # Calculate scaling factor while maintaining aspect ratio
            width_ratio = container_width / frame_width
            height_ratio = container_height / frame_height
            scale = min(width_ratio, height_ratio)
                    
            # Resize image if needed
            if scale < 1:
                new_width = int(frame_width * scale)
                new_height = int(frame_height * scale)
                img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
                    
            ImgTks = ImageTk.PhotoImage(image=img)
            self.camera.imgtk = ImgTks
            self.camera.configure(image=ImgTks)
        return False

    def _update_fps(self):
        # FPS monitoring
        self.fps_counter += 1
        if time.time() - self.fps_start_time >= 1.0:
            self.current_fps = self.fps_counter
                    
            # Enhanced FPS output with debug info
            if self.debug_mode:
                queue_size = self.yolo_thread.frame_queue.qsize()
                result_size = self.yolo_thread.result_queue.qsize()
                last_inference = self.yolo_thread.last_inference_time
                print(f"FPS: {self.current_fps} | YOLO: {last_inference:.1f}ms | Queue: {queue_size}/{result_size}")
            else:
                print(f"FPS: {self.current_fps}")
                    
            self.fps_counter = 0
            self.fps_start_time = time.time()
