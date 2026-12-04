#include <SPI.h>
#include <WiFiNINA.h>
#include <WiFiUdp.h>
#include <Wire.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_BNO055.h>
#include <utility/imumaths.h>
#include "arduino_secrets.h"   // SECRET_SSID dan SECRET_PASS

// ======================= KONFIGURASI =======================
#define USE_MAG           0     // 0 = IMUPLUS (tanpa magnetometer, disarankan), 1 = NDOF
#define QUAT_INVERT       0     // ubah ke 1 jika TOP(g) dan TOP(q) di Serial selalu beda
#define STABLE_MS         300   // blok harus diam sekian ms sebelum state dihitung
#define SEND_PERIOD_MS    60
#define SERIAL_PERIOD_MS  200
#define BLOCK_ID          A

// Urutan sisi sesuai sumbu sensor: 0:+X  1:-X  2:+Y  3:-Y  4:+Z  5:-Z
// 'W' = putih penuh, 'R' = merah penuh, 'D' = diagonal
// CONTOH SAJA. WAJIB diganti sesuai blok Anda (lihat tahap pemetaan).
// const char FACE_TYPE[6] = {'W', 'R', 'W', 'R', 'D', 'D'}; // konfig block C
// const char FACE_TYPE[6] = {'W', 'R', 'W', 'R', 'D', 'D'}; // konfig block B & D
const char FACE_TYPE[6] = {'W', 'R', 'R', 'W', 'D', 'D'}; // konfig block A


// Kode state diagonal menurut gambar diagram, urutan putar searah jarum jam
// (dilihat dari atas): segitiga merah di kiri-atas=6, kanan-atas=3,
// kanan-bawah=4, kiri-bawah=5
const int DIAG_CODE[4] = {6, 3, 4, 5};
// ===========================================================

Adafruit_BNO055 bno = Adafruit_BNO055(55);

int status = WL_IDLE_STATUS;
char ssid[] = SECRET_SSID;
char pass[] = SECRET_PASS;
unsigned int localPort = 8800;
WiFiUDP Udp;
WiFiUDP UdpCmd;                 // menerima perintah dari Python (kalibrasi)
#define CMD_PORT 8801
byte byteIP[4];

char ReplyBuffer[200];
char serialBuffer[220];

const char* FACE_NAME[6] = {"+X", "-X", "+Y", "-Y", "+Z", "-Z"};
const float AXIS[6][3] = {{1,0,0},{-1,0,0},{0,1,0},{0,-1,0},{0,0,1},{0,0,-1}};
// Sumbu tepi referensi yang terletak di bidang sisi (untuk menghitung putaran sisi diagonal)
const float EDGE[6][3] = {{0,1,0},{0,1,0},{0,0,1},{0,0,1},{1,0,0},{1,0,0}};

float diagOffset[6] = {0, 0, 0, 0, 0, 0};
bool  diagCal[6]    = {false, false, false, false, false, false};

imu::Quaternion q, qPrev;
bool still = false;
bool stableNow = false;   // blok sudah diam cukup lama (dipakai saat kalibrasi)
int calFace = -1;         // sisi atas saat kalibrasi terakhir dicoba
unsigned long stillSince = 0;
unsigned long lastSend = 0, lastSerial = 0;
// --- pelacakan perintah (dikirim ke Python sebagai paket KBDBG tiap 1 detik) ---
unsigned long cmdPolls = 0;    // berapa kali soket perintah (8801) diperiksa
unsigned long cmdRx = 0;       // berapa paket perintah yang benar-benar masuk
int lastCmdLen = 0;            // panjang paket perintah terakhir
unsigned long lastDbg = 0;
bool cmdLed = false;           // LED di Nano berganti nyala/mati tiap perintah masuk

int curFace = -1;      // indeks sisi atas (0-5), -1 = belum diketahui
int curCode = 0;       // state diagram 1-6, 0 = belum valid
int count = 0;
int motion = 1;        // 0 = diam, 1 = bergerak (kompatibel dengan KBS4 lama)
float eX = 0, eY = 0, eZ = 0;

float offsetValue[3];
float GAIN[3] = {10, 10, 10};
uint8_t calSys = 0, calGyro = 0, calAcc = 0, calMag = 0;

// ---------------------- Wi-Fi ----------------------
void printWifiStatus() {
  Serial.print("SSID: ");
  Serial.println(WiFi.SSID());
  IPAddress ip = WiFi.localIP();
  Serial.print("IP Address: ");
  Serial.println(ip);
  byteIP[0] = ip[0]; byteIP[1] = ip[1]; byteIP[2] = ip[2]; byteIP[3] = ip[3];
  Serial.print("RSSI: ");
  Serial.print(WiFi.RSSI());
  Serial.println(" dBm");
}

void wifiInit() {
  if (WiFi.status() == WL_NO_MODULE) {
    Serial.println("Communication with WiFi module failed!");
    while (true);
  }
  String fv = WiFi.firmwareVersion();
  if (fv < WIFI_FIRMWARE_LATEST_VERSION) Serial.println("Please upgrade the firmware");

  while (status != WL_CONNECTED) {
    Serial.print("Attempting to connect to SSID: ");
    Serial.println(ssid);
    status = WiFi.begin(ssid, pass);
    delay(5000);
  }
  Serial.println("Connected to WiFi");
  printWifiStatus();
  Udp.begin(localPort + 10 + BLOCK_ID);   // port lokal unik: 8811 untuk B1, 8812 untuk B2, dst.
  Serial.println("UDP started on port 8800");
}

// ---------------------- Fungsi orientasi ----------------------
// Sisi atas dari quaternion: sumbu sensor yang paling mengarah ke atas (world Z)
int topFaceFromQuat(imu::Quaternion qq) {
  int best = -1;
  float bz = 0.9;   // toleransi kemiringan sekitar 25 derajat
  for (int i = 0; i < 6; i++) {
    imu::Vector<3> w = qq.rotateVector(imu::Vector<3>(AXIS[i][0], AXIS[i][1], AXIS[i][2]));
    if (w.z() > bz) { bz = w.z(); best = i; }
  }
  return best;
}

// Sisi atas dari vektor gravitasi (pembanding / cross-check)
int topFaceFromGravity() {
  imu::Vector<3> g = bno.getVector(Adafruit_BNO055::VECTOR_GRAVITY);
  float a[3] = {(float)g.x(), (float)g.y(), (float)g.z()};
  int ax = 0;
  for (int i = 1; i < 3; i++) if (fabs(a[i]) > fabs(a[ax])) ax = i;
  if (fabs(a[ax]) < 8.8) return -1;
  return ax * 2 + (a[ax] > 0 ? 0 : 1);
}

// Sudut tepi referensi sisi f terhadap sumbu X dunia (derajat)
float edgeAngle(imu::Quaternion qq, int f) {
  imu::Vector<3> w = qq.rotateVector(imu::Vector<3>(EDGE[f][0], EDGE[f][1], EDGE[f][2]));
  return atan2(w.y(), w.x()) * 180.0 / PI;
}

int diagCodeOf(int f, float ang) {
  float d = diagOffset[f] - ang;     // putaran searah jarum jam menambah d
  d = fmod(d, 360.0);
  if (d < 0) d += 360.0;
  int quad = ((int)((d + 45.0) / 90.0)) % 4;
  return DIAG_CODE[quad];
}

void evaluateState() {
  int f = topFaceFromQuat(q);
  if (f < 0) return;                 // miring, abaikan
  int code = 0;
  char t = FACE_TYPE[f];
  if (t == 'W') code = 1;
  else if (t == 'R') code = 2;
  else if (t == 'D') {
    if (diagCal[f]) code = diagCodeOf(f, edgeAngle(q, f));
    else code = 0;                   // belum dikalibrasi
  }
  if (f != curFace || code != curCode) {
    sprintf(serialBuffer, ">> BERUBAH: sisi %s (%c) -> state %d", FACE_NAME[f], t, code);
    Serial.println(serialBuffer);
    if (t == 'D' && !diagCal[f]) Serial.println("   Sisi diagonal ini belum dikalibrasi, kirim 'c' (lihat petunjuk)");
  }
  curFace = f;
  curCode = code;
}

// Kalibrasi sisi diagonal yang sedang di atas: posisi saat ini dianggap state 6.
// Mengembalikan 0 = OK, 1 = blok miring, 2 = sisi atas bukan diagonal, 3 = blok masih bergerak
int calibrateDiag() {
  int f = topFaceFromQuat(q);
  calFace = f;
  if (f < 0) return 1;
  if (FACE_TYPE[f] != 'D') return 2;
  if (!stableNow) return 3;
  diagOffset[f] = edgeAngle(q, f);
  diagCal[f] = true;
  return 0;
}

const char* calMsg(int r) {
  switch (r) {
    case 0: return "OK";
    case 1: return "GAGAL: blok miring";
    case 2: return "GAGAL: sisi atas bukan diagonal";
    default: return "GAGAL: blok masih bergerak";
  }
}

void printCalResult(int r) {
  if (r == 0) {
    sprintf(serialBuffer, "Kalibrasi OK untuk sisi %s: dianggap state 6 (merah kiri-atas)", FACE_NAME[calFace]);
  } else {
    sprintf(serialBuffer, "Kalibrasi %s", calMsg(r));
  }
  Serial.println(serialBuffer);
}

// Perintah lewat USB: 'c' = kalibrasi
void handleSerial() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == 'c' || c == 'C') printCalResult(calibrateDiag());
  }
}

// Perintah lewat Wi-Fi (UDP port 8801): "CAL" = kalibrasi, lalu kirim balasan KBACK ke pengirim
void handleCommand() {
  cmdPolls++;
  int n = UdpCmd.parsePacket();
  if (n <= 0) return;
  cmdRx++;
  lastCmdLen = n;
  cmdLed = !cmdLed;
  digitalWrite(LED_BUILTIN, cmdLed ? HIGH : LOW);
  char buf[16];
  int len = UdpCmd.read(buf, sizeof(buf) - 1);
  if (len <= 0) return;
  buf[len] = 0;
  if (strncmp(buf, "CAL", 3) == 0) {
    int r = calibrateDiag();
    printCalResult(r);
    // Balasan lewat broadcast ke port data 8800 (jalur yang sama dengan paket KBS4/KBS5):
    // KBACK | ID | hasil (0 OK, 1 miring, 2 bukan diagonal, 3 bergerak) | sisi | KBX
    IPAddress bip(byteIP[0], byteIP[1], byteIP[2], 255);
    Udp.beginPacket(bip, 8800);
    sprintf(ReplyBuffer, "KBACK\t%d\t%d\t%d\tKBX", BLOCK_ID, r, calFace);
    Udp.write(ReplyBuffer);
    Udp.endPacket();
  }
}

// ---------------------- setup & loop ----------------------
void setup() {
  Serial.begin(115200);
  wifiInit();
  WiFi.noLowPowerMode();   // matikan mode hemat daya Wi-Fi supaya paket perintah tidak tertahan

#if USE_MAG
  bool ok = bno.begin(OPERATION_MODE_NDOF);
#else
  bool ok = bno.begin(OPERATION_MODE_IMUPLUS);
#endif
  if (!ok) {
    Serial.println("Ooops, no BNO055 detected ... Check your wiring or I2C ADDR!");
    while (1);
  }
  delay(1000);
  bno.setExtCrystalUse(true);
  Serial.println("BNO055 OK");
  Serial.print("Block ID: ");
  Serial.println(BLOCK_ID);

  offsetValue[0] = analogRead(A0) / 10;
  offsetValue[1] = analogRead(A1) / 10;
  offsetValue[2] = analogRead(A2) / 10;

  pinMode(LED_BUILTIN, OUTPUT);
  UdpCmd.begin(CMD_PORT);
  Serial.println("Perintah: 'c' lewat Serial, atau tombol c di bdt_receiver.py (Wi-Fi, port 8801)");
  Serial.println("Kalibrasi = sisi diagonal di atas, posisi state 6, lalu perintah c");
}

void loop() {
  unsigned long now = millis();
  if (now - lastSend < SEND_PERIOD_MS) return;
  lastSend = now;

  // --- baca quaternion ---
  q = bno.getQuat();
  q.normalize();
#if QUAT_INVERT
  q = q.conjugate();
#endif

  // --- deteksi diam ---
  float dot = fabs(q.w() * qPrev.w() + q.x() * qPrev.x() + q.y() * qPrev.y() + q.z() * qPrev.z());
  qPrev = q;
  if (dot > 0.99998) {
    if (!still) { still = true; stillSince = now; }
  } else {
    still = false;
  }
  motion = still ? 0 : 1;
  bool stable = still && (now - stillSince >= STABLE_MS);
  stableNow = stable;

  handleSerial();     // perintah kalibrasi lewat USB
  handleCommand();    // perintah kalibrasi lewat Wi-Fi

  if (stable) evaluateState();

  // --- data tambahan (kompatibel dengan KBS4 lama) ---
  imu::Vector<3> eu = bno.getVector(Adafruit_BNO055::VECTOR_EULER);
  eX = eu.x(); eY = eu.y(); eZ = eu.z();
  bno.getCalibration(&calSys, &calGyro, &calAcc, &calMag);

  float sensorValue[3];
  sensorValue[0] = GAIN[0] * ((float)(analogRead(A0)) / 10 - offsetValue[0]);
  sensorValue[1] = GAIN[1] * ((float)(analogRead(A1)) / 10 - offsetValue[1]);
  sensorValue[2] = GAIN[2] * ((float)(analogRead(A2)) / 10 - offsetValue[2]);

  // --- kirim UDP ---
  IPAddress remoteIp(byteIP[0], byteIP[1], byteIP[2], 255);

  // Paket lama (tidak diubah)
  Udp.beginPacket(remoteIp, 8800);
  sprintf(ReplyBuffer, "KBS4\t%d\t%d\t%.1f\t%.1f\t%.1f\t%.0f\t%.0f\t%.0f\tKBX",
          count, motion, eX, eY, eZ,
          sensorValue[0], sensorValue[1], sensorValue[2]);
  Udp.write(ReplyBuffer);
  Udp.endPacket();

  // Paket baru: KBS5 | counter | indeks sisi (0-5, -1 tak diketahui) | state 1-6 (0 belum valid) | stabil | KBX
  Udp.beginPacket(remoteIp, 8800);
  sprintf(ReplyBuffer, "KBS5\t%d\t%d\t%d\t%d\t%d\tKBX", BLOCK_ID, count, curFace, curCode, stable ? 1 : 0);
  Udp.write(ReplyBuffer);
  Udp.endPacket();
  count++;

  // Pelacakan: KBDBG | ID | jumlah pemeriksaan | jumlah perintah masuk | panjang terakhir | KBX
  if (now - lastDbg >= 1000) {
    lastDbg = now;
    Udp.beginPacket(remoteIp, 8800);
    sprintf(ReplyBuffer, "KBDBG\t%d\t%lu\t%lu\t%d\tKBX", BLOCK_ID, cmdPolls, cmdRx, lastCmdLen);
    Udp.write(ReplyBuffer);
    Udp.endPacket();
  }

  // --- tampilkan di Serial Monitor ---
  if (now - lastSerial >= SERIAL_PERIOD_MS) {
    lastSerial = now;
    int fg = topFaceFromGravity();
    int fq = topFaceFromQuat(q);
    float ang = (fq >= 0) ? edgeAngle(q, fq) : 0;
    sprintf(serialBuffer,
            "B%d | TOP(g)=%s TOP(q)=%s | tipe=%c | state=%d | diam=%d stabil=%d | tepi=%.0f | Cal S%d G%d A%d M%d",
            BLOCK_ID,
            fg >= 0 ? FACE_NAME[fg] : "--",
            fq >= 0 ? FACE_NAME[fq] : "--",
            fq >= 0 ? FACE_TYPE[fq] : '-',
            curCode, still ? 1 : 0, stable ? 1 : 0, ang,
            calSys, calGyro, calAcc, calMag);
    Serial.println(serialBuffer);
  }
}
