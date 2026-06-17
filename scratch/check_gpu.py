import os
os.environ["KERAS_BACKEND"] = "torch"
import torch
import keras

print(f"PyTorch version: {torch.__version__}")
print(f"CUDA available: {torch.cuda.is_available()}")
if torch.cuda.is_available():
    print(f"GPU device: {torch.cuda.get_device_name(0)}")

print(f"Keras version: {keras.__version__}")
print(f"Keras backend: {keras.backend.backend()}")

from keras import ops
import numpy as np

# Quick test of a keras op
x = ops.ones((2, 2))
print(f"Keras op test successful, result shape: {x.shape}")
