import torch
import numpy as np
import soundfile as sf
from transformers import VoiceboxModel, VoiceboxTokenizer

def synthesize_audio(text, output_filename="output.wav"):
    model_id = "facebook/voicebox"
    
    device = "cuda" if torch.cuda.is_available() else "cpu"
    
    tokenizer = VoiceboxTokenizer.from_pretrained(model_id)
    model = VoiceboxModel.from_pretrained(model_id).to(device)
    
    inputs = tokenizer(text, return_tensors="pt").to(device)
    
    with torch.no_grad():
        generation = model.generate(
            **inputs, 
            max_new_tokens=1000,
            do_sample=True,
            temperature=0.8
        )
    
    audio_data = generation.cpu().numpy().squeeze()
    
    sample_rate = 16000
    sf.write(output_filename, audio_data, sample_rate)
    print(f"Archivo guardado exitosamente en: {output_filename}")

if __name__ == "__main__":
    test_text = "Hello, this is a test of the voicebox speech synthesis system running in a local virtual environment."
    try:
        synthesize_audio(test_text)
    except Exception as e:
        print(f"Error durante la síntesis: {e}")
