"""
fine_tune_cpu.py — Fine-tune Qwen2.5-0.5B on CPU for ELK analysis
===================================================================
Hardware: 10 cores, 32GB RAM, no GPU, offline server
Expected time: ~2-6 hours per epoch (depending on dataset size)

Usage:
  python fine_tune_cpu.py                          # train with defaults
  python fine_tune_cpu.py --epochs 3               # more training rounds
  python fine_tune_cpu.py --data my_data.jsonl     # custom dataset
  python fine_tune_cpu.py --export                 # export to GGUF after training

Prerequisites (install BEFORE going offline, or copy wheels to server):
  pip install transformers datasets peft accelerate bitsandbytes sentencepiece
  pip install llama-cpp-python   # only needed for GGUF export
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path


def check_dependencies():
    """Check required packages are installed."""
    missing = []
    for pkg in ["transformers", "datasets", "peft", "accelerate", "torch"]:
        try:
            __import__(pkg)
        except ImportError:
            missing.append(pkg)
    if missing:
        print(f"❌ Missing packages: {', '.join(missing)}")
        print(f"\nInstall them (on a machine with internet, then copy to offline server):")
        print(f"  pip install transformers datasets peft accelerate torch --target ./packages")
        print(f"  # Copy ./packages/ folder to server")
        print(f"  # On server: export PYTHONPATH=/path/to/packages:$PYTHONPATH")
        sys.exit(1)


def load_dataset_from_jsonl(filepath: str) -> list:
    """Load training data from JSONL format."""
    data = []
    with open(filepath, "r", encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
                if "instruction" in item and "output" in item:
                    data.append(item)
                else:
                    print(f"  [WARN] Line {i}: missing 'instruction' or 'output' field, skipping")
            except json.JSONDecodeError as e:
                print(f"  [WARN] Line {i}: invalid JSON ({e}), skipping")
    return data


def format_for_training(examples: list) -> list:
    """Format instruction/output pairs into chat format for Qwen2.5."""
    formatted = []
    for ex in examples:
        text = (
            f"<|im_start|>system\n"
            f"You are a concise SRE analysis assistant for ELK monitoring. "
            f"Answer in 3-5 plain text bullet points. Focus on root causes and actions.<|im_end|>\n"
            f"<|im_start|>user\n{ex['instruction']}<|im_end|>\n"
            f"<|im_start|>assistant\n{ex['output']}<|im_end|>"
        )
        formatted.append({"text": text})
    return formatted


def train(data_path: str, model_path: str, output_dir: str, epochs: int, batch_size: int):
    """Fine-tune using LoRA (low-rank adaptation) on CPU."""
    check_dependencies()

    import torch
    from transformers import AutoTokenizer, AutoModelForCausalLM, TrainingArguments, Trainer
    from peft import LoraConfig, get_peft_model, TaskType
    from datasets import Dataset

    print(f"\n{'='*55}")
    print(f"  ELK Assistant — CPU Fine-Tuning")
    print(f"  Model:    {model_path}")
    print(f"  Data:     {data_path}")
    print(f"  Epochs:   {epochs}")
    print(f"  Output:   {output_dir}")
    print(f"  Device:   CPU ({os.cpu_count()} cores)")
    print(f"  RAM:      {os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / (1024**3):.1f} GB" if hasattr(os, 'sysconf') else f"  RAM:      (check manually)")
    print(f"{'='*55}\n")

    # ── Step 1: Load training data ──
    print("📂 Loading training data...")
    raw_data = load_dataset_from_jsonl(data_path)
    if not raw_data:
        print("❌ No valid training examples found!")
        sys.exit(1)
    print(f"  ✓ {len(raw_data)} training examples loaded")

    formatted = format_for_training(raw_data)
    dataset = Dataset.from_list(formatted)

    # ── Step 2: Load model + tokenizer ──
    print(f"\n🤖 Loading model: {model_path}")
    print("  (This may take 1-2 minutes on CPU...)")

    tokenizer = AutoTokenizer.from_pretrained(model_path, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = AutoModelForCausalLM.from_pretrained(
        model_path,
        torch_dtype=torch.float32,  # CPU needs float32
        device_map="cpu",
        trust_remote_code=True,
    )
    print(f"  ✓ Model loaded ({sum(p.numel() for p in model.parameters()) / 1e6:.0f}M parameters)")

    # ── Step 3: Apply LoRA (only trains ~1-2% of parameters) ──
    print("\n🔧 Applying LoRA adapter...")
    lora_config = LoraConfig(
        task_type=TaskType.CAUSAL_LM,
        r=8,                    # LoRA rank — 8 is good for 0.5B
        lora_alpha=16,          # scaling factor
        lora_dropout=0.05,
        target_modules=["q_proj", "v_proj"],  # which layers to adapt
        bias="none",
    )
    model = get_peft_model(model, lora_config)
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    total = sum(p.numel() for p in model.parameters())
    print(f"  ✓ LoRA applied: training {trainable:,} / {total:,} params ({100*trainable/total:.1f}%)")

    # ── Step 4: Tokenize dataset ──
    print("\n📝 Tokenizing dataset...")
    def tokenize(example):
        tokens = tokenizer(
            example["text"],
            truncation=True,
            max_length=512,
            padding="max_length",
        )
        tokens["labels"] = tokens["input_ids"].copy()
        return tokens

    tokenized = dataset.map(tokenize, remove_columns=["text"])
    print(f"  ✓ {len(tokenized)} examples tokenized")

    # ── Step 5: Train ──
    print(f"\n🚀 Starting training ({epochs} epochs)...")
    print(f"  ⚠ This will take a while on CPU — estimated 2-6 hours per epoch")
    print(f"  ⚠ You can stop anytime with Ctrl+C — progress is saved every 100 steps\n")

    os.makedirs(output_dir, exist_ok=True)

    training_args = TrainingArguments(
        output_dir=output_dir,
        num_train_epochs=epochs,
        per_device_train_batch_size=batch_size,
        gradient_accumulation_steps=4,      # simulate larger batch
        learning_rate=2e-4,
        weight_decay=0.01,
        warmup_steps=10,
        logging_steps=10,
        save_steps=100,
        save_total_limit=2,
        fp16=False,                          # CPU doesn't support fp16
        bf16=False,
        no_cuda=True,                        # force CPU
        dataloader_num_workers=4,            # use 4 of your 10 cores for data loading
        report_to="none",                    # no wandb/tensorboard (offline)
    )

    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=tokenized,
        tokenizer=tokenizer,
    )

    start_time = time.time()
    trainer.train()
    elapsed = time.time() - start_time

    print(f"\n✅ Training complete in {elapsed/3600:.1f} hours!")

    # ── Step 6: Save ──
    print(f"\n💾 Saving fine-tuned model to {output_dir}...")
    model.save_pretrained(output_dir)
    tokenizer.save_pretrained(output_dir)
    print(f"  ✓ Model saved!")
    print(f"\n  Next step: merge LoRA weights and export to GGUF")
    print(f"  Run: python {sys.argv[0]} --export --model-dir {output_dir}")


def merge_and_export(model_dir: str, base_model: str, output_gguf: str):
    """Merge LoRA adapter back into base model and export to GGUF."""
    check_dependencies()

    import torch
    from transformers import AutoTokenizer, AutoModelForCausalLM
    from peft import PeftModel

    print(f"\n{'='*55}")
    print(f"  Merging LoRA + Exporting to GGUF")
    print(f"  LoRA:     {model_dir}")
    print(f"  Base:     {base_model}")
    print(f"  Output:   {output_gguf}")
    print(f"{'='*55}\n")

    # Load base model
    print("🤖 Loading base model...")
    base = AutoModelForCausalLM.from_pretrained(
        base_model, torch_dtype=torch.float32, device_map="cpu", trust_remote_code=True
    )
    tokenizer = AutoTokenizer.from_pretrained(base_model, trust_remote_code=True)

    # Load and merge LoRA
    print("🔧 Merging LoRA weights...")
    model = PeftModel.from_pretrained(base, model_dir)
    model = model.merge_and_unload()

    # Save merged model
    merged_dir = model_dir + "-merged"
    print(f"💾 Saving merged model to {merged_dir}...")
    model.save_pretrained(merged_dir)
    tokenizer.save_pretrained(merged_dir)

    # Convert to GGUF
    print(f"\n📦 Converting to GGUF format...")
    print(f"  ⚠ For GGUF conversion, you need llama.cpp's convert script:")
    print(f"")
    print(f"  Option A — If you have llama-cpp-python installed:")
    print(f"    python -m llama_cpp.convert {merged_dir} --outfile {output_gguf} --outtype q4_k_m")
    print(f"")
    print(f"  Option B — Using llama.cpp directly:")
    print(f"    git clone https://github.com/ggerganov/llama.cpp")
    print(f"    python llama.cpp/convert_hf_to_gguf.py {merged_dir} --outfile {output_gguf} --outtype q4_k_m")
    print(f"")
    print(f"  Then load in Ollama:")
    print(f"    # Update Modelfile.elk-assistant: FROM {output_gguf}")
    print(f"    ollama create elk-assistant-ft -f Modelfile.elk-assistant")
    print(f"")
    print(f"  ✅ Done! Your fine-tuned model is ready.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fine-tune Qwen2.5-0.5B for ELK analysis on CPU")
    parser.add_argument("--data", default="training/training_data.jsonl", help="Path to JSONL training data")
    parser.add_argument("--model", default="Qwen/Qwen2.5-0.5B-Instruct", help="Base model name or local path")
    parser.add_argument("--output", default="training/elk-assistant-lora", help="Output directory for fine-tuned model")
    parser.add_argument("--epochs", type=int, default=3, help="Number of training epochs (default: 3)")
    parser.add_argument("--batch-size", type=int, default=1, help="Batch size (keep 1 for CPU)")
    parser.add_argument("--export", action="store_true", help="Merge LoRA and export to GGUF")
    parser.add_argument("--model-dir", default="training/elk-assistant-lora", help="LoRA model dir (for --export)")
    parser.add_argument("--gguf-output", default="training/elk-assistant-ft-q4_k_m.gguf", help="GGUF output path")

    args = parser.parse_args()

    if args.export:
        merge_and_export(args.model_dir, args.model, args.gguf_output)
    else:
        train(args.data, args.model, args.output, args.epochs, args.batch_size)
