# Train a small model on your own data (idea A17)

Atlas never trains anything by itself and never sends your conversations anywhere for training. If you want a small
local brain that talks the way you like, you can make one yourself in an afternoon, for free:

1. **Export your examples.** Settings → Backups → *Download training examples* gives a JSON Lines file of the
   answers you rated with a thumbs up (and your notes on the ones you rated down). Read it first: remove anything
   you would not want inside a model.
2. **Fine-tune.** Open the free Unsloth notebook for Llama 3.2 3B ("Llama-3.2 (1B and 3B) Conversational") in Google
   Colab with a free T4 GPU, upload your file, and run the cells. It trains a LoRA adapter in about 15–30 minutes
   for a few hundred examples. With your own NVIDIA graphics card (8 GB or more, see *gpu_status* in Atlas) the
   same notebook runs locally.
3. **Save as GGUF.** The notebook's last cells save the model as a `.gguf` file (choose `q4_k_m`). Download it and
   put it in Atlas's folder (Documents\Atlas).
4. **Add it to Atlas.** Ask Atlas: *add my model my-atlas.gguf as my-atlas*. Atlas asks first, then runs
   `ollama create` for you (Ollama must be installed).
5. **Test before you switch.** Settings → *Test this brain* runs Atlas's checks on it; switch only if it passes
   (idea A150). The public benchmark samples (`python tests/benchmark_check.py my-atlas`) compare it with llama3.2.

A small fine-tuned model learns your style and common requests; it does not become smarter than the model it
started from. Keep a strong brain as a backup for hard questions.
