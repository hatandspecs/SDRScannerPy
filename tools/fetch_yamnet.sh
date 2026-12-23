#!/usr/bin/env bash
# fetch_yamnet.sh -- download the YAMNet audio classifier for the scanner's
# experimental voice/music detection (scanner_server.py --experimental-classify).
#
# YAMNet is Google's AudioSet classifier: 521 sound classes, including
# Speech and Music, from 0.975 s of 16 kHz audio. The TFLite build is the one
# MediaPipe publishes; the class names come from the TensorFlow models repo.
# Files go in sdrscannerpy/models/ (gitignored). Both SHA-256 digests are
# pinned here, as with dsd-neo: the class map comes from a branch, not a
# release, and a file that does not match is deleted and the script fails.
# To update, download both, check them, and change the digests together.
set -euo pipefail
cd "$(dirname "$0")/../sdrscannerpy"
mkdir -p models
get() {   # url file
    if [ ! -s "models/$2" ]; then
        curl -fsSL --retry 3 -o "models/$2.part" "$1"
        mv "models/$2.part" "models/$2"
    fi
}
get https://storage.googleapis.com/mediapipe-models/audio_classifier/yamnet/float32/1/yamnet.tflite yamnet.tflite
get https://raw.githubusercontent.com/tensorflow/models/master/research/audioset/yamnet/yamnet_class_map.csv yamnet_class_map.csv
cd models
printf '%s  %s\n' \
    4d8b4a53282dc83ef04e3e7dbc4fbc98082e34e44ed798e16c3a0cdd4c584faf yamnet.tflite \
    cdf24d193e196d9e95912a2667051ae203e92a2ba09449218ccb40ef787c6df2 yamnet_class_map.csv \
    > SHA256SUMS
if ! sha256sum -c SHA256SUMS; then
    rm -f yamnet.tflite yamnet_class_map.csv
    echo "checksum mismatch; the downloads were deleted" >&2
    exit 1
fi
ls -l yamnet.tflite yamnet_class_map.csv
