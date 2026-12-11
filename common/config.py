"""Constants shared by the sender and the receiver."""

# Audio format
SAMPLE_RATE = 16000        # Hz
CHANNELS = 1               # mono
SAMPLE_WIDTH = 2           # bytes per sample (16 bit)
FRAME_MS = 20              # audio carried by one packet

SAMPLES_PER_FRAME = SAMPLE_RATE * FRAME_MS // 1000
FRAME_BYTES = SAMPLES_PER_FRAME * CHANNELS * SAMPLE_WIDTH
PACKETS_PER_SECOND = 1000 // FRAME_MS

# Network
AUDIO_PORT = 5004          # receiver listens here for audio
FEEDBACK_PORT = 5005       # sender listens here for feedback

# Receiver reports
FEEDBACK_INTERVAL_MS = 500
FEEDBACK_TIMEOUT_MS = 2000  # sender keeps its last values after this

# Jitter buffer
BUFFER_MIN_MS = 40
BUFFER_MAX_MS = 400
FIXED_BUFFER_MS = (60, 100, 200)  # baseline settings used in experiments
