import os, glob

p2t_dir = r"C:\Users\ldjdi\AppData\Roaming\pix2text\1.1"
print("=== Pix2Text model directories ===")
for entry in os.listdir(p2t_dir):
    d = os.path.join(p2t_dir, entry)
    if os.path.isdir(d):
        onnx = glob.glob(os.path.join(d, "**/*.onnx"), recursive=True)
        pt = glob.glob(os.path.join(d, "**/*.pt"), recursive=True)
        pth = glob.glob(os.path.join(d, "**/*.pth"), recursive=True)
        ckpt = glob.glob(os.path.join(d, "**/*.ckpt"), recursive=True)
        total = len([f for f in os.listdir(d) if not f.startswith(".")])
        print(f"  {entry}: files={total} onnx={len(onnx)} pt={len(pt)} pth={len(pth)} ckpt={len(ckpt)}")
