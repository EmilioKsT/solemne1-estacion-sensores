/* Sketch individual del sensor de pulso  -  Anexo 12.1 del informe.
   Sirve para DOS cosas:
     1) la demostracion individual que pide el Item 2 de la rubrica;
     2) calibrar el UMBRAL: el Serial Plotter dibuja la senal cruda y el umbral,
        y se ve si los latidos realmente cruzan la linea.
   Serial Monitor / Serial Plotter a 115200 baudios. */

#include <PulseSensorPlayground.h>

const int PIN_PULSO = A0;
const int UMBRAL    = 525;   // valor por defecto; ajustalo si no detecta

PulseSensorPlayground pulseSensor;
int bpm = 0;

void setup() {
  Serial.begin(115200);

  pulseSensor.analogInput(PIN_PULSO);
  pulseSensor.blinkOnPulse(LED_BUILTIN);   // el LED de la placa late con tu pulso
  pulseSensor.setThreshold(UMBRAL);

  if (!pulseSensor.begin()) {
    Serial.println("No arranco el PulseSensor: revisa el cableado.");
  }
}

void loop() {
  if (pulseSensor.sawStartOfBeat()) {      // true una sola vez por latido
    bpm = pulseSensor.getBeatsPerMinute();
  }

  Serial.print("Senal:");
  Serial.print(pulseSensor.getLatestSample());
  Serial.print("\tUmbral:"); Serial.print(UMBRAL);
  Serial.print("\tBPM:");    Serial.println(bpm);

  delay(10);   // 50 puntos por segundo, suficiente para el Plotter
}
