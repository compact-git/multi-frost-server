"""呼びかけ言葉の聞き取り(AI アシスタントの常駐プログラムと学習で使う。numpy / openWakeWord が要る)。

- builtin:<名前>  … openWakeWord に入っている英語のモデル(例: hey_jarvis)
- それ以外        … このキットで学習したモデル(openWakeWord の音の特徴 16×96 を入力にした小さなネット、model.npz)
"""
import json
import os

import numpy as np

import wakeword_store as store


def _mlp(params, x):
    h = np.maximum(0, x @ params["w1"] + params["b1"])
    z = h @ params["w2"] + params["b2"]
    return 1 / (1 + np.exp(-z))


class Detector:
    def __init__(self, ident, threshold=0.6):
        self.threshold = threshold
        self.hits = 0
        if (ident or "").startswith("builtin:"):
            from openwakeword.model import Model
            name = ident.split(":", 1)[1]
            self.model = Model(wakeword_models=[name], inference_framework="onnx")
            self.kind, self.label = "builtin", name
            return
        d = store.model_dir(ident)
        path = os.path.join(d, "model.npz")
        if not os.path.exists(path):
            raise RuntimeError("この呼びかけ言葉はまだ学習が終わっていません")
        with open(os.path.join(d, "meta.json"), encoding="utf-8") as f:
            meta = json.load(f)
        z = np.load(path)
        self.params = {k: z[k] for k in z.files}
        from openwakeword.utils import AudioFeatures
        self.feat = AudioFeatures(inference_framework="onnx")
        self.kind, self.label = "custom", meta.get("phrase", ident)
        self.threshold = float(meta.get("threshold", threshold)) if threshold == 0.6 else threshold

    def reset(self):
        self.hits = 0
        if self.kind == "builtin":
            self.model.reset()
        else:
            self.feat.reset()

    def score(self, frame):
        if self.kind == "builtin":
            return max(self.model.predict(frame).values())
        self.feat(frame)
        x = self.feat.get_features(16).reshape(1, -1).astype(np.float32)
        return float(_mlp(self.params, x)[0, 0])

    def hit(self, frame):
        # 2 回続けて超えたら反応(1 回だけの誤反応を減らす)
        if self.score(frame) >= self.threshold:
            self.hits += 1
            if self.hits >= 2:
                self.hits = 0
                return True
        else:
            self.hits = 0
        return False
