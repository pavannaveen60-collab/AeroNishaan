from ..ports.repositories import Report, ReportRepository, ReportStatus, utc_now
from ..ports.vision import VisionPort


class ProcessingService:
    def __init__(
        self,
        report_repository: ReportRepository,
        vision: VisionPort | None = None,
    ):
        self.report_repository = report_repository
        self.vision = vision

    def process(self, report: Report, owner_id: str) -> Report:
        if self.vision is None:
            report.status = ReportStatus.REVIEW
            report.updated_at = utc_now()
            return self.report_repository.update(report, owner_id)

        try:
            image = b""
            if getattr(report, "image_key", None):
                # Route/service composition may supply private image bytes separately.
                # The provider is not invoked when no image provider adapter is available.
                raise NotImplementedError("private image content adapter is not wired")
            analysis = self.vision.analyze(image, "application/octet-stream")
            if analysis.category is not None:
                report.category = analysis.category
            report.status = ReportStatus.REVIEW
        except (NotImplementedError, Exception):
            report.status = ReportStatus.REVIEW
        return self.report_repository.update(report, owner_id)
