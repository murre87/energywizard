"""ThermiaHusdataHeatPumpDriver: tunt omslag kring pump.py (Thermia Diplomat Optimum G3
via en Husdata H66 Modbus-gateway). Register-karta, skalningsfaktorer och gateway-kvirkar
rörs inte - de ligger kvar i pump.py precis som idag, bara nådda via gränssnittet här.

set_operating_mode tar - för nu - samma råa heltalskoder som pump.set_operating_mode alltid
tagit (main.py anropar den så idag). En riktig normaliserad enum-mappning (string -> kod)
är ett medvetet senare steg (Fas 5, när ett andra värmepumpsmärke faktiskt behöver en
annan mappning att jämföra mot) - att gissa en mappning nu utan att verifiera den mot en
riktig andra implementation hade varit att införa en bugg, inte ta bort en."""
from drivers import thermia_pump as pump
from drivers.heatpump import HeatPumpDriver


class ThermiaHusdataHeatPumpDriver(HeatPumpDriver):
    # Kompressorns varmvattenladdning stoppar vid pressostaten, inte vid stoppregistret (0208):
    # bara startvärdet (0212) skrivs, se water_setpoints.py
    WATER_START_ONLY = True
    WATER_START_RANGE = (30.0, 55.0)  # installatörsmenyn SERVICE -> HOT WATER -> START
    WATER_STOP_RANGE = (50.0, 65.0)   # TOPH. STOP: bara legionellamål skriver det (water_setpoints.plan)

    def read_sensors(self) -> dict:
        return pump.read_sensors() or {}

    room_target_step = 1.0                   # pumpen sparar bara hela grader (15,5 läses tillbaka som 15): systemtestet ändrar 1 °C

    def read_room_target(self):
        """Rumsbörvärdet ur pumpens register (room_temp_setpoint, tiondelar läses som °C). Gör att systemtestet kan prova
        styrningen och sätta tillbaka värdet efteråt."""
        v = pump.read_room_setpoint()
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None

    def set_room_temp(self, target_c: float) -> bool:
        # Husdata-registret vill ha tiondelar (pump.set_room_temp); drivrutinens gränssnitt tar °C (#151)
        return bool(pump.set_room_temp(int(round(float(target_c) * 10))))

    def set_water_stop_temp(self, target_c: float) -> bool:
        return bool(pump.set_water_stop_temp(target_c))

    def set_water_start_temp(self, target_c: float) -> bool:
        return bool(pump.set_water_start_temp(target_c))

    def read_water_setpoints(self):
        return pump.read_water_setpoints()

    def set_heating_start_temp(self, target_c: float) -> bool:
        return bool(pump.set_heating_start_temp(target_c))

    def set_operating_mode(self, mode) -> bool:
        return bool(pump.set_operating_mode(mode))
