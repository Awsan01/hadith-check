"""bge-m3 identifiers and sizes, importable without loading PyTorch."""

MODEL_ID = "BAAI/bge-m3"
MODEL_REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
MODEL_TAG = f"{MODEL_ID}@{MODEL_REVISION[:8]}"  # stored with every indexed chunk
DIM = 1024
VOCAB_SIZE = 250002
