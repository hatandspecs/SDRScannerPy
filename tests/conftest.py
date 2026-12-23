"""The program lives in ../sdrscannerpy as plain modules (no package):
put it on the import path, as running a script from that folder would."""
import os
import sys

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sdrscannerpy")
sys.path.insert(0, SRC)
