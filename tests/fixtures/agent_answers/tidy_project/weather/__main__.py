import sys

from weather.readings import load_readings
from weather.summary import summary

print("\n".join(summary(load_readings(sys.argv[1]))))
