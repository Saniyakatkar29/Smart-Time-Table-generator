"""
Convert trained Keras LSTM -> ONNX for fast CPU inference (web server).

Requires (training / one-time conversion only):
  pip install tensorflow tf2onnx

Usage (from repo root):
  python backend/convert_to_onnx.py
"""
import json
import os
import sys
import tempfile
import zipfile

_BASE = os.path.dirname(os.path.abspath(__file__))
_OUTPUTS = os.path.join(_BASE, "..", "Final_Outputs")
_KERAS = os.path.join(_OUTPUTS, "lstm_model.keras")
_ONNX = os.path.join(_OUTPUTS, "lstm_model.onnx")

_BN_STRIP = ("renorm", "renorm_clipping", "renorm_momentum")


def _strip_bn_keys(obj):
    if isinstance(obj, dict):
        if obj.get("class_name") == "BatchNormalization" and "config" in obj:
            for k in _BN_STRIP:
                obj["config"].pop(k, None)
        for v in obj.values():
            _strip_bn_keys(v)
    elif isinstance(obj, list):
        for item in obj:
            _strip_bn_keys(item)


def _patched_keras_path() -> str:
    tmp = tempfile.mkdtemp(prefix="lstm_onnx_")
    out = os.path.join(tmp, "lstm_model_patched.keras")
    with zipfile.ZipFile(_KERAS, "r") as zin:
        config = json.loads(zin.read("config.json"))
        _strip_bn_keys(config)
        patched_config = json.dumps(config).encode("utf-8")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
            for name in zin.namelist():
                data = patched_config if name == "config.json" else zin.read(name)
                zout.writestr(name, data)
    return out


def main():
    if not os.path.isfile(_KERAS):
        print(f"[ERROR] Keras model not found: {_KERAS}")
        print("Run: python backend/train_lstm.py")
        sys.exit(1)

    import shutil
    import numpy as np
    import tensorflow as tf
    import tf2onnx

    patched = _patched_keras_path()
    try:
        print("[INFO] Loading trained Keras model...")
        model = tf.keras.models.load_model(patched, compile=False)

        sample = np.zeros((4, 6), dtype=np.float32)
        ref = model(sample, training=False).numpy()

        print("[INFO] Exporting to ONNX via tf.function...")
        @tf.function(input_signature=[tf.TensorSpec([None, 6], tf.float32, name="input")])
        def predict(x):
            return model(x, training=False)

        model_proto, _ = tf2onnx.convert.from_function(
            predict,
            input_signature=[tf.TensorSpec([None, 6], tf.float32, name="input")],
            opset=13,
        )
        with open(_ONNX, "wb") as f:
            f.write(model_proto.SerializeToString())

        import onnxruntime as ort
        sess = ort.InferenceSession(_ONNX, providers=["CPUExecutionProvider"])
        inp = sess.get_inputs()[0].name
        onnx_out = sess.run(None, {inp: sample})[0]
        max_diff = float(np.max(np.abs(ref - onnx_out)))
        print(f"[OK] Saved: {_ONNX}  (max diff vs Keras: {max_diff:.6f})")
        if max_diff > 0.01:
            print("[WARN] ONNX output diverges from Keras — re-check conversion.")
    finally:
        shutil.rmtree(os.path.dirname(patched), ignore_errors=True)


if __name__ == "__main__":
    main()
