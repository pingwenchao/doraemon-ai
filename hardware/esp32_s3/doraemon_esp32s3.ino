/**
 * 哆啦A梦 AI 伴侣 - ESP32-S3 轻量实体机器人参考固件 (#7)
 *
 * 依赖库（Arduino Library Manager）：
 * - WebSocketsClient (by Markus Sattler)
 * - ArduinoJson (by Benoit Blanchon, v7)
 * - Adafruit_SSD1306 / Adafruit_GFX（可选 0.96" OLED 面部表情）
 * - ESP32Servo（可选点头/摇头舵机）
 *
 * 硬件引脚建议（ESP32-S3-DevKitC）：
 * - INMP441 I2S 麦克风：SCK=4, WS=5, SD=6
 * - MAX98357A I2S 功放：BCLK=15, LRC=16, DIN=7
 * - OLED SSD1306 (I2C)：SDA=8, SCL=9
 * - 头部水平舵机 (SG90)：PWM=10
 * - RGB 状态 LED：R=11, G=12, B=13
 */

#include <WiFi.h>
#include <WebSocketsClient.h>
#include <ArduinoJson.h>

// ====== 请修改为你的 Wi-Fi 与大脑后端地址 ======
const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASS = "YOUR_WIFI_PASSWORD";
const char* WS_HOST   = "192.168.1.100";
const uint16_t WS_PORT = 8765;
const char* DEVICE_TOKEN = "";  // 与后端 .env 中 DEVICE_AUTH_TOKEN 保持一致
const char* DEVICE_ID = "dora_esp32_01";

WebSocketsClient webSocket;
unsigned long lastHeartbeatMs = 0;

void applyHardwareAction(JsonObject action) {
  const char* emotion = action["emotion"] | "neutral";
  const char* faceId = action["face_id"] | "normal";
  int yaw = action["servo"]["head_yaw"] | 0;
  int r = action["led_rgb"][0] | 0;
  int g = action["led_rgb"][1] | 150;
  int b = action["led_rgb"][2] | 230;

  Serial.printf("[ACTION] emotion=%s face=%s yaw=%d led=(%d,%d,%d)\n",
                emotion, faceId, yaw, r, g, b);
  // TODO: 在此调用 OLED 绘图函数切换 faceId 表情、写入 PWM 舵机角度与 RGB LED
}

void onWsEvent(WStype_t type, uint8_t* payload, size_t length) {
  if (type == WStype_CONNECTED) {
    Serial.println("[WS] Connected to Doraemon Brain!");
    JsonDocument doc;
    doc["type"] = "register";
    doc["device_id"] = DEVICE_ID;
    doc["device_type"] = "esp32_s3";
    doc["name"] = "床头ESP32哆啦A梦";
    JsonArray caps = doc["capabilities"].to<JsonArray>();
    caps.add("oled_face");
    caps.add("led_rgb");
    caps.add("servo");

    String out;
    serializeJson(doc, out);
    webSocket.sendTXT(out);
    return;
  }

  if (type == WStype_TEXT) {
    JsonDocument doc;
    if (deserializeJson(doc, payload, length)) return;
    const char* msgType = doc["type"] | "";

    if (strcmp(msgType, "hardware_action") == 0) {
      applyHardwareAction(doc.as<JsonObject>());
    } else if (strcmp(msgType, "text_delta") == 0) {
      Serial.print(doc["text"] | "");
    } else if (strcmp(msgType, "turn_end") == 0) {
      Serial.println();
    } else if (strcmp(msgType, "proactive") == 0) {
      Serial.printf("\n[PROACTIVE] %s\n", doc["text"] | "");
      if (doc["hardware_action"].is<JsonObject>()) {
        applyHardwareAction(doc["hardware_action"].as<JsonObject>());
      }
    }
  }
}

void setup() {
  Serial.begin(115200);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) {
    delay(400);
    Serial.print(".");
  }
  Serial.printf("\n[WiFi] IP: %s\n", WiFi.localIP().toString().c_str());

  String wsPath = "/ws/device";
  if (strlen(DEVICE_TOKEN) > 0) {
    wsPath += "?token=";
    wsPath += DEVICE_TOKEN;
  }
  webSocket.begin(WS_HOST, WS_PORT, wsPath.c_str());
  webSocket.onEvent(onWsEvent);
  webSocket.setReconnectInterval(3000);
}

void loop() {
  webSocket.loop();
  unsigned long now = millis();
  if (now - lastHeartbeatMs > 20000) {
    lastHeartbeatMs = now;
    webSocket.sendTXT("{\"type\":\"heartbeat\"}");
  }
}
