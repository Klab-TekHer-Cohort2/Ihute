from pathlib import Path

from classifier import get_classifier
from storage import UPLOAD_DIR


def analyze_report(report) -> None:
    """Run the image classifier for an uploaded photo; officer review remains authoritative."""
    if not report.image_path:
        report.ai_advice = (
            "Your report was received. An automatic diagnosis is not available yet. "
            "An agricultural officer in your sector will review your report."
        )
        return

    image_path = UPLOAD_DIR / Path(report.image_path)
    prediction = get_classifier().predict(image_path.read_bytes())
    if prediction["crop"] != report.crop:
        report.ai_advice = (
            f"The photo appears to show {prediction['crop']}, not {report.crop}. "
            "An agricultural officer will review your report."
        )
        return

    report.predicted_disease = prediction["prediction"]
    report.confidence = prediction["confidence"]
