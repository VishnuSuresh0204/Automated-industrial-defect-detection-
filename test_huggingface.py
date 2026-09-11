from transformers import pipeline

MODEL_NAME = "gfichetdc/casting-defect-vit"

print("Loading Hugging Face model...")

classifier = pipeline(
    "image-classification",
    model=MODEL_NAME
)

image_path = "./test.jpg"

print("Analyzing image...")
results = classifier(image_path)

print("\nPrediction Results:")
for result in results:
    print(f"{result['label']}: {result['score']:.4f}")