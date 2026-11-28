import os
import torch
import soundfile as sf
from transformers import VoiceboxForConditionalGeneration, AutoTokenizer

def synthesize_audio(text, output_filename="output.wav"):
    model_id = "facebook/voicebox-base"
    
    device = "cuda" if torch.cuda.is_available() else "cpu"
    
    tokenizer = AutoTokenizer.from_pretrained(model_id)
    model = VoiceboxForConditionalGeneration.from_pretrained(model_id).to(device)
    
    inputs = tokenizer(text, return_tensors="pt").to(device)
    
    with torch.no_grad():
        generation = model.generate(**inputs, generation_config=model.generation_config)
    
    audio_data = generation.cpu().numpy().squeeze()
    
    sf.write(output_filename, audio_data, samplerate=16000)
    print(f"Audio guardado correctamente en: {os.path.abspath(output_filename)}")

if __name__ == "__main__":
    text_input = "Hello, this is a test of the Voicebox speech synthesis system running in a Python environment."
    synthesize_audio(text_input)
