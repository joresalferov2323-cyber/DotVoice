# Third-party notices
- Python: https://www.python.org/ — PSF license; preserve the runtime LICENSE.txt.
- PySide6 Essentials / Shiboken6: https://doc.qt.io/qtforpython-6/ — LGPLv3/GPL/commercial licensing. Distributed as separate replaceable dynamic libraries, not statically linked; corresponding upstream source and notices are available from https://download.qt.io/official_releases/QtForPython/ and https://code.qt.io/cgit/pyside/pyside-setup.git/. See distribution metadata and Qt license files. Users may replace the libraries and debug modifications under applicable LGPL terms.
- Sherpa-ONNX: https://github.com/k2-fsa/sherpa-onnx — Apache-2.0.
- Zipformer small Russian model: https://huggingface.co/alphacep/vosk-model-small-ru — Apache-2.0. Converted/prepared by sherpa-onnx; model download https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-small-zipformer-ru-2024-09-18.tar.bz2. This project uses the int8 encoder/joiner and upstream decoder/tokens without weight changes. See https://k2-fsa.github.io/sherpa/onnx/pretrained_models/offline-transducer/zipformer-transducer-models.html .
- Vosk fallback / Russian small model: https://alphacephei.com/vosk/models — Apache-2.0.
- NumPy, SciPy: BSD-style licenses. sounddevice: MIT; pywinauto: BSD; comtypes: MIT; pywin32: Python Software Foundation / open-source terms.
- The portable distribution retains each Python package's dist-info license files; see runtime/Lib/site-packages.
- WiX Toolset: https://github.com/wixtoolset/wix3/releases/tag/wix3141rtm — MS-RL (installer build tool).
