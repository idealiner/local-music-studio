# Third-party components

The MIT license in this repository covers this app and its adapters. No third-party model weights, binary runtimes or personal recordings are included in the source ZIP.

- **ACE-Step native CPU backend**: [upstream](https://github.com/ace-step/acestep.vst3), [MIT license](https://github.com/ace-step/acestep.vst3/blob/master/LICENSE). Tested with v0.1.1. Download/setup and model licenses are separate from this wrapper.
- **ACE-Step 1.5 source**: [upstream and license](https://github.com/ace-step/ACE-Step-1.5/blob/main/LICENSE). The individual GGUF/text-encoder assets retain their upstream model-card terms.
- **RVC**: [upstream](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI), MIT license. The local conversion/training adapters use its public modules and training loop. The upstream copyright notice is retained in `LICENSES/RVC-MIT.txt`.
- **Demucs**: [upstream license](https://github.com/facebookresearch/demucs/blob/main/LICENSE), MIT. Used through the separately installed Python package and verified local checkpoint. The original Meta repository is archived; review the exact package/fork you install.
- **PySide6/Qt, PyTorch, Transformers, FAISS, NumPy, SciPy, FFmpeg and Bubblewrap** remain separately installed dependencies under their respective licenses. None are relicensed or bundled here.

Testing of the original local setup used public VocalSet sung-vowel examples. Those media and transformed examples are not included in this source distribution. VocalSet attribution: Wilkins, Seetharaman, Wahl and Pardo (2018), *VocalSet: A Singing Voice Dataset*, ISMIR 2018, [dataset](https://zenodo.org/records/1442513), CC BY 4.0. The public RVC benchmark voice and all personal/test-trained voice weights are also excluded.

## Separate offline installer

The optional offline installer bundles the installed CPU dependencies, Python, audio tools and the named public base checkpoints. Their license texts, source pointers and model provenance are retained under the installed `LICENSES/` directory and Python distribution metadata. `BUNDLE_MANIFEST.json` identifies the payload. These components retain their original licenses; the MIT app license does not replace them. Personal trained singer checkpoints and recordings are excluded.
