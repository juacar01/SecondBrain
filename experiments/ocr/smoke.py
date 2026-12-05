import torch, bitsandbytes as bnb
print("torch", torch.__version__, "cuda", torch.version.cuda, "gpu", torch.cuda.get_device_name(0), torch.cuda.get_device_capability(0))
print("arches", torch.cuda.get_arch_list())
x = torch.randn(512, 512, device="cuda", dtype=torch.bfloat16); print("matmul bf16 ok", (x @ x).shape)
for name, cls in (("8bit", bnb.nn.Linear8bitLt), ("4bit", bnb.nn.Linear4bit)):
    m = (cls(64, 64, has_fp16_weights=False) if name == "8bit" else cls(64, 64, compute_dtype=torch.bfloat16)).cuda()
    print("bnb", name, "ok", m(torch.randn(2, 64, device="cuda", dtype=torch.bfloat16)).shape)
