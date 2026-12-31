from marsad.models.accounts import (  # noqa: F401
    AuditLog,
    Invite,
    Role,
    RolePermission,
    SessionToken,
    SystemSetting,
    User,
    UserPermission,
    UserRole,
)
from marsad.models.preferences import RoleTemplate, UserPreference  # noqa: F401
from marsad.models.engines import (  # noqa: F401
    Engine, EngineBatch, EngineDecision, EngineRun, MergeRun, Notification,
)
from marsad.models.monitoring import Item, ItemVersion, Outlet, Source  # noqa: F401
from marsad.models.analysis import Entity, EntityMention, Statement, Story  # noqa: F401
from marsad.models.claims import Claim, ClaimItem, Evidence, Verdict  # noqa: F401
from marsad.models.labs import MediaCheck, MediaFile, TrustedStamp  # noqa: F401
from marsad.models.ratings import Methodology, Reply, ReviewLabel, Score  # noqa: F401
from marsad.models.cases import Case, CaseDocument, CaseMember, CaseRecord, CustodyLog, Draft, SanctionEntry  # noqa: F401
from marsad.models.reports import AlertDelivery, Exercise, Report, Submission  # noqa: F401
from marsad.models.classroom import (  # noqa: F401
    Assignment, AssignmentAnswer, ChallengeEntry, ClassMember, LessonProgress, TrainingClass, WeeklyChallenge,
    Certificate, ClassInvite, CustomLesson, HintUse, PeerReview,
)
from marsad.models.tools import OfficialFigure, Promise, Snapshot, Tip  # noqa: F401
from marsad.models.org import ApiToken, ApprovalRequest, Correction, Webhook, WebhookDelivery  # noqa: F401
from marsad.models.campaigns import Campaign  # noqa: F401
from marsad.models.desk import Contact, ContactLink, ContactLog, ContactShare, InfoRequest, PrepublishCheck, Translation  # noqa: F401
from marsad.models.observatory import Bulletin, ClaimPlace, SeasonRule, VerificationNote  # noqa: F401
from marsad.models.analytics import ItemFacet  # noqa: F401
from marsad.models.capabilities import (  # noqa: F401
    BreachIncident, DataSubjectRequest, LiveSegment, LiveSession, PartnerFeed, PartnerVerdict, TextVector,
)
from marsad.models.privacy import ClaimSender, SenderViewGrant  # noqa: F401 — الخصوصية (J1)
from marsad.models.deskx import (  # noqa: F401 — أدوات المكتب (J5)
    CrisisEntry, CrisisEvent, CrisisLink, LegalRisk, SpeakerLink, SpeakerProfile, VerdictPage,
)
from marsad.models.quality import EvalExample, EvalRun, FactcheckReview  # noqa: F401 — جودة التحليل العربي (K3)
from marsad.models.newsroom import (  # noqa: F401 — إدارة غرفة الأخبار (K5)
    CoalitionItem, Desk, DeskMember, Handoff, Project, ProjectLink, ShiftSlot, StaffTraining,
)
from marsad.models.reach import AudioSource, CardCode, OsmFeature, Prebunk, ReachCount, SiteSignal  # noqa: F401 — الوصول والتفاعل (K6)
from marsad.models.agents import AssistantGrant, VerificationAgent, VerificationPlan  # noqa: F401 — المساعد ووكلاء التحقق وخططه (O2)
from marsad.models.glossary import GlossaryTerm  # noqa: F401 — قاموس المصطلحات للترجمة والعربيزي (O1)
from marsad.models.editorial import ClaimMerge, Publication  # noqa: F401 — الدمج وسجل النشر (Q2، 0043)

import marsad.classroom.trash  # noqa: E402,F401 — يُخفي المحذوفات من كل استعلام (يُسجَّل عند تحميل النماذج)
