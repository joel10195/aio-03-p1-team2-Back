"""비전 기록과 사용자별 질문의 저장·조회. SQL은 이 파일에서만 다룹니다."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from psycopg import Connection
from psycopg.types.json import Jsonb

from backend.vision.errors import ApplicationError, Conflict, NotFound
from backend.vision.models.common import DataObject
from backend.vision.models.manifests import BundleManifest
from backend.vision.repositories.postgres import MotionDatabase


def now() -> str:
    return datetime.now(UTC).isoformat()


def encode(value: object) -> Jsonb:
    return Jsonb(value)


def decode(row: dict | None) -> DataObject | None:
    if row is None:
        return None
    return {
        key: value.isoformat()
        if isinstance(value, datetime)
        else str(value)
        if isinstance(value, uuid.UUID)
        else value
        for key, value in row.items()
    }


class MotionRepository:
    def __init__(self, database: MotionDatabase):
        self.database = database
        # 스키마 변경은 schema.sql을 명시적으로 적용합니다. 서버 기동 때 DDL을 실행하지 않습니다.
        self._rows(
            "SELECT id,upload_status,byte_size,sha256 FROM motion_photos LIMIT 0"
        )

        self._rows(
            "SELECT user_id,question,updated_at FROM motion_analysis_questions LIMIT 0"
        )
        self._rows("SELECT final_part_index FROM motion_events LIMIT 0")
        self._rows("SELECT event_id,sources FROM motion_event_analyses LIMIT 0")

    def get_question(self, owner_id: str) -> DataObject | None:
        rows = self._rows(
            "SELECT question,updated_at FROM motion_analysis_questions WHERE user_id=%s",
            (owner_id,),
        )
        return rows[0] if rows else None

    def save_question(self, owner_id: str, question: str) -> DataObject:
        with self.database.connect() as connection:
            return decode(
                connection.execute(
                    "INSERT INTO motion_analysis_questions(user_id,question) VALUES (%s,%s) "
                    "ON CONFLICT (user_id) DO UPDATE SET question=EXCLUDED.question,updated_at=now() "
                    "RETURNING question,updated_at",
                    (owner_id, question),
                ).fetchone()
            )

    def _rows(self, query: str, parameters: Sequence[object] = ()) -> list[DataObject]:
        with self.database.connect() as connection:
            return [decode(row) for row in connection.execute(query, parameters)]

    def camera(self, camera_id: str, owner_id: str) -> DataObject:
        rows = self._rows(
            "SELECT * FROM cameras WHERE id=%s AND owner_id=%s", (camera_id, owner_id)
        )
        if not rows:
            raise NotFound("카메라")
        return rows[0]

    def _owned(self, entity: str, identifier: str, owner_id: str | None) -> DataObject:
        # 하위 데이터에 owner_id를 중복 저장하지 않고 카메라까지 연결해서 확인합니다.
        sources = {
            "run": "motion_runs m JOIN cameras c ON c.id=m.camera_id",
            "event": "motion_events m JOIN motion_runs r ON r.id=m.run_id JOIN cameras c ON c.id=r.camera_id",
            "part": "motion_parts m JOIN motion_events e ON e.id=m.event_id JOIN motion_runs r ON r.id=e.run_id JOIN cameras c ON c.id=r.camera_id",
            "photo": "motion_photos m JOIN motion_parts p ON p.id=m.part_id JOIN motion_events e ON e.id=p.event_id JOIN motion_runs r ON r.id=e.run_id JOIN cameras c ON c.id=r.camera_id",
            "analysis": "motion_analyses m JOIN motion_parts p ON p.id=m.part_id JOIN motion_events e ON e.id=p.event_id JOIN motion_runs r ON r.id=e.run_id JOIN cameras c ON c.id=r.camera_id",
        }
        query = f"SELECT m.* FROM {sources[entity]} WHERE m.id=%s"
        parameters: list[object] = [identifier]
        if owner_id is not None:
            query += " AND c.owner_id=%s"
            parameters.append(owner_id)
        rows = self._rows(query, parameters)
        if not rows:
            raise NotFound(
                {
                    "run": "실행",
                    "event": "사건",
                    "part": "사진 묶음",
                    "photo": "사진",
                    "analysis": "분석",
                }[entity]
            )
        return rows[0]

    def get_run(self, run_id: str, owner_id: str | None = None) -> DataObject:
        return self._owned("run", run_id, owner_id)

    def get_event(self, event_id: str, owner_id: str | None = None) -> DataObject:
        return self._owned("event", event_id, owner_id)

    def get_part(self, part_id: str, owner_id: str | None = None) -> DataObject:
        return self._owned("part", part_id, owner_id)

    def get_photo(self, photo_id: str, owner_id: str) -> DataObject:
        return self._owned("photo", photo_id, owner_id)

    def get_analysis(self, analysis_id: str, owner_id: str) -> DataObject:
        return self._owned("analysis", analysis_id, owner_id)

    def create_run(self, run_id: str, camera_id: str, config: DataObject) -> None:
        with self.database.connect() as connection:
            connection.execute(
                "INSERT INTO motion_runs(id,camera_id,config,requested_at) VALUES (%s,%s,%s,%s)",
                (run_id, camera_id, encode(config), now()),
            )

    def start_run(self, run_id: str, started_at: datetime) -> None:
        with self.database.connect() as connection:
            connection.execute(
                "UPDATE motion_runs SET started_at=%s,status=CASE WHEN status='stopping' THEN 'stopping' ELSE 'running' END "
                "WHERE id=%s AND status IN ('starting','running','stopping')",
                (started_at.isoformat(), run_id),
            )

    def stop_run(self, run_id: str) -> None:
        with self.database.connect() as connection:
            connection.execute(
                "UPDATE motion_runs SET status='stopping' WHERE id=%s AND status IN ('starting','running')",
                (run_id,),
            )

    def finish_run(self, run_id: str, status: str, error_message: str | None) -> None:
        with self.database.connect() as connection:
            connection.execute(
                "UPDATE motion_runs SET status=%s,finished_at=%s,error_message=%s WHERE id=%s AND (status!='failed' OR %s='failed')",
                (status, now(), error_message, run_id, status),
            )
            connection.execute(
                "UPDATE motion_events SET capture_state='interrupted' WHERE run_id=%s AND capture_state='collecting'",
                (run_id,),
            )

    def recover(self) -> None:
        """서버 시작 시 끊긴 작업의 상태만 정리합니다. AI 요청을 자동 재시도하지 않습니다."""
        with self.database.connect() as connection:
            stamp = now()
            connection.execute(
                "UPDATE motion_runs SET status='failed',finished_at=%s,error_message='서버 재시작으로 실행이 중단됐습니다.' "
                "WHERE status IN ('starting','running','stopping')",
                (stamp,),
            )
            connection.execute(
                "UPDATE motion_events SET capture_state='interrupted' WHERE capture_state='collecting'"
            )
            connection.execute(
                "UPDATE motion_analyses SET status='failed',finished_at=%s,error_message='서버 재시작으로 분석 결과를 확인하지 못했습니다.' "
                "WHERE status='running'",
                (stamp,),
            )
            connection.execute(
                "UPDATE motion_event_analyses SET status='failed',finished_at=%s,error_message='서버 재시작으로 사건 분석 결과를 확인하지 못했습니다.' "
                "WHERE status='running'",
                (stamp,),
            )

    def list_runs(self, owner_id: str, limit: int) -> list[DataObject]:
        return self._rows(
            "SELECT r.* FROM motion_runs r JOIN cameras c ON c.id=r.camera_id WHERE c.owner_id=%s "
            "ORDER BY r.requested_at DESC,r.id DESC LIMIT %s",
            (owner_id, limit),
        )

    def list_events(
        self, owner_id: str, run_id: str | None, limit: int
    ) -> list[DataObject]:
        query = "SELECT e.* FROM motion_events e JOIN motion_runs r ON r.id=e.run_id JOIN cameras c ON c.id=r.camera_id WHERE c.owner_id=%s"
        parameters: list[object] = [owner_id]
        if run_id is not None:
            self.get_run(run_id, owner_id)
            query += " AND e.run_id=%s"
            parameters.append(run_id)
        return self._rows(
            query + " ORDER BY e.detected_at DESC,e.id DESC LIMIT %s",
            [*parameters, limit],
        )

    def list_parts(
        self, event_id: str, owner_id: str, after: int, limit: int
    ) -> list[DataObject]:
        self.get_event(event_id, owner_id)
        return self._rows(
            "SELECT * FROM motion_parts WHERE event_id=%s AND part_index>%s ORDER BY part_index LIMIT %s",
            (event_id, after, limit),
        )

    def list_photos(self, part_id: str) -> list[DataObject]:
        return self._rows(
            "SELECT * FROM motion_photos WHERE part_id=%s ORDER BY sequence_no",
            (part_id,),
        )

    def list_analyses(
        self, part_id: str, owner_id: str, limit: int
    ) -> list[DataObject]:
        self.get_part(part_id, owner_id)
        return self._rows(
            "SELECT * FROM motion_analyses WHERE part_id=%s ORDER BY created_at DESC,id DESC LIMIT %s",
            (part_id, limit),
        )

    def register_bundle(self, bundle: BundleManifest, photos: list[DataObject]) -> str:
        """묶음과 pending 사진을 한 트랜잭션으로 등록합니다. 아직 AI에 보내지 않습니다."""
        part_id = str(
            uuid.uuid5(
                uuid.NAMESPACE_URL, f"motion:part:{bundle.event_id}:{bundle.part_index}"
            )
        )
        with self.database.connect() as connection:
            # 같은 묶음의 동시 재등록도 직렬화합니다. 사진 ID와 경로는 재시도에도 같습니다.
            connection.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (part_id,)
            )
            if connection.execute(
                "SELECT id FROM motion_parts WHERE id=%s", (part_id,)
            ).fetchone():
                # 기존 DB에도 로컬 manifest 재접수로 종료 순번을 복구합니다.
                if bundle.episode_end:
                    connection.execute(
                        "UPDATE motion_events SET capture_state='closed',final_part_index=%s WHERE id=%s",
                        (bundle.part_index, bundle.event_id),
                    )
                return part_id
            # 상태 확인부터 사건 등록까지 실행 행을 잠급니다. finish_run의 UPDATE와
            # 직렬화해 종료 처리 뒤 collecting 사건이 새로 삽입되는 것을 막습니다.
            run = decode(
                connection.execute(
                    "SELECT r.*,c.owner_id FROM motion_runs r JOIN cameras c ON c.id=r.camera_id WHERE r.id=%s FOR UPDATE OF r",
                    (bundle.run_id,),
                ).fetchone()
            )
            if run is None or run["started_at"] is None:
                raise ApplicationError(
                    "INVALID_CAPTURE", "촬영 시작 정보가 없는 실행입니다."
                )
            detected_at = datetime.fromisoformat(run["started_at"]) + timedelta(
                seconds=bundle.trigger_sec
            )
            state = (
                "closed"
                if bundle.episode_end
                else (
                    "interrupted"
                    if run["status"] in ("stopped", "failed")
                    else "collecting"
                )
            )
            connection.execute(
                "INSERT INTO motion_events(id,run_id,detected_at,capture_state) VALUES (%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING",
                (bundle.event_id, bundle.run_id, detected_at.isoformat(), state),
            )
            if bundle.episode_end:
                connection.execute(
                    "UPDATE motion_events SET capture_state='closed',final_part_index=%s WHERE id=%s",
                    (bundle.part_index, bundle.event_id),
                )
            metadata = {
                name: getattr(bundle, name)
                for name in (
                    "start_sec",
                    "end_sec",
                    "context_complete",
                    "evidence_complete",
                )
            }
            connection.execute(
                "INSERT INTO motion_parts(id,event_id,part_index,metadata) VALUES (%s,%s,%s,%s)",
                (part_id, bundle.event_id, bundle.part_index, encode(metadata)),
            )
            for sequence, photo in enumerate(photos, start=1):
                photo_id = str(
                    uuid.uuid5(uuid.NAMESPACE_URL, f"motion:photo:{part_id}:{sequence}")
                )
                connection.execute(
                    "INSERT INTO motion_photos(id,part_id,sequence_no,storage_key,timestamp_sec,byte_size,sha256) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    (
                        photo_id,
                        part_id,
                        sequence,
                        f"{run['owner_id']}/{bundle.run_id}/{part_id}/{photo_id}.jpg",
                        photo["timestamp_sec"],
                        photo["byte_size"],
                        photo["sha256"],
                    ),
                )
        return part_id

    def ready_photo(self, photo_id: str) -> None:
        # Storage 원본의 바이트 수·해시를 확인한 작업자만 호출합니다.
        with self.database.connect() as connection:
            connection.execute(
                "UPDATE motion_photos SET upload_status='ready' WHERE id=%s",
                (photo_id,),
            )

    @staticmethod
    def _require_ready(connection: Connection, part_id: str) -> None:
        rows = connection.execute(
            "SELECT upload_status FROM motion_photos WHERE part_id=%s", (part_id,)
        ).fetchall()
        if not rows or any(row["upload_status"] != "ready" for row in rows):
            raise Conflict(
                "사진 저장이 끝나지 않았습니다. pending 사진은 분석할 수 없습니다."
            )

    def queue_auto_analysis(
        self, part_id: str, model_name: str, default_question: str
    ) -> None:
        with self.database.connect() as connection:
            # 사건의 질문·모델을 첫 자동 분석에 맞춥니다. 중간에 질문을 수정해도
            # 같은 사건의 묶음들이 서로 다른 조건으로 분석되지 않습니다.
            event = connection.execute(
                "SELECT e.id FROM motion_events e JOIN motion_parts p ON p.event_id=e.id "
                "WHERE p.id=%s FOR UPDATE OF e",
                (part_id,),
            ).fetchone()
            connection.execute(
                "SELECT id FROM motion_parts WHERE id=%s FOR UPDATE", (part_id,)
            )
            self._require_ready(connection, part_id)
            exists = connection.execute(
                "SELECT 1 FROM motion_analyses WHERE part_id=%s AND origin='auto'",
                (part_id,),
            ).fetchone()
            if not exists:
                previous = connection.execute(
                    "SELECT a.question,a.model_name FROM motion_analyses a "
                    "JOIN motion_parts p ON p.id=a.part_id WHERE p.event_id=%s AND a.origin='auto' "
                    "ORDER BY p.part_index LIMIT 1",
                    (event["id"],),
                ).fetchone()
                row = connection.execute(
                    "SELECT q.question FROM motion_parts p JOIN motion_events e ON e.id=p.event_id "
                    "JOIN motion_runs r ON r.id=e.run_id JOIN cameras c ON c.id=r.camera_id "
                    "LEFT JOIN motion_analysis_questions q ON q.user_id=c.owner_id WHERE p.id=%s",
                    (part_id,),
                ).fetchone()
                # 사건의 첫 자동 분석 등록 시점에 질문을 고정합니다.
                self._insert_analysis(
                    connection,
                    part_id,
                    "auto",
                    previous["question"]
                    if previous
                    else row["question"] or default_question,
                    previous["model_name"] if previous else model_name,
                )

    @staticmethod
    def _insert_analysis(
        connection: Connection,
        part_id: str,
        origin: str,
        question: str,
        model_name: str,
    ) -> str:
        analysis_id = str(uuid.uuid4())
        connection.execute(
            "INSERT INTO motion_analyses(id,part_id,origin,question,model_name,created_at) VALUES (%s,%s,%s,%s,%s,%s)",
            (analysis_id, part_id, origin, question, model_name, now()),
        )
        return analysis_id

    def create_analysis(
        self, part_id: str, owner_id: str, question: str, model_name: str
    ) -> DataObject:
        self.get_part(part_id, owner_id)
        with self.database.connect() as connection:
            self._require_ready(connection, part_id)
            analysis_id = self._insert_analysis(
                connection, part_id, "manual", question, model_name
            )
        return self.get_analysis(analysis_id, owner_id)

    def claim_analysis(self) -> DataObject | None:
        with self.database.connect() as connection:
            job = decode(
                connection.execute(
                    "SELECT * FROM motion_analyses WHERE status='queued' ORDER BY created_at,id LIMIT 1 FOR UPDATE SKIP LOCKED"
                ).fetchone()
            )
            if job is not None:
                connection.execute(
                    "UPDATE motion_analyses SET status='running' WHERE id=%s",
                    (job["id"],),
                )
                job["status"] = "running"
            return job

    def finish_analysis(
        self,
        analysis_id: str,
        result: DataObject | None,
        error_message: str | None,
        latency_ms: int,
    ) -> None:
        with self.database.connect() as connection:
            connection.execute(
                "UPDATE motion_analyses SET status=%s,result=%s,error_message=%s,finished_at=%s,latency_ms=%s WHERE id=%s AND status='running'",
                (
                    "succeeded" if result is not None else "failed",
                    encode(result) if result is not None else None,
                    error_message,
                    now(),
                    latency_ms,
                    analysis_id,
                ),
            )

    @staticmethod
    def _event_part_analyses(connection: Connection, event_id: str) -> list[DataObject]:
        return [
            decode(row)
            for row in connection.execute(
                "SELECT p.id AS part_id,p.part_index,p.metadata,a.id AS analysis_id,"
                "a.question,a.model_name,a.status,a.result,a.error_message,"
                "a.created_at,a.finished_at,a.latency_ms "
                "FROM motion_parts p LEFT JOIN motion_analyses a ON a.part_id=p.id AND a.origin='auto' "
                "WHERE p.event_id=%s ORDER BY p.part_index",
                (event_id,),
            )
        ]

    def event_part_analyses(self, event_id: str) -> list[DataObject]:
        with self.database.connect() as connection:
            return self._event_part_analyses(connection, event_id)

    def get_event_synthesis(self, event_id: str) -> DataObject | None:
        rows = self._rows(
            "SELECT * FROM motion_event_analyses WHERE event_id=%s", (event_id,)
        )
        return rows[0] if rows else None

    def claim_event_analysis(self) -> DataObject | None:
        """마지막 순번까지 모든 자동 분석이 확정된 사건만 한 번 접수합니다."""
        with self.database.connect() as connection:
            event = connection.execute(
                "SELECT e.id FROM motion_events e WHERE e.capture_state='closed' "
                "AND e.final_part_index>1 "
                "AND NOT EXISTS (SELECT 1 FROM motion_event_analyses s WHERE s.event_id=e.id) "
                "AND (SELECT count(*) FROM motion_parts p WHERE p.event_id=e.id)=e.final_part_index "
                "AND (SELECT max(p.part_index) FROM motion_parts p WHERE p.event_id=e.id)=e.final_part_index "
                "AND NOT EXISTS (SELECT 1 FROM motion_parts p "
                "LEFT JOIN motion_analyses a ON a.part_id=p.id AND a.origin='auto' "
                "WHERE p.event_id=e.id AND (a.id IS NULL OR a.status NOT IN ('succeeded','failed'))) "
                "ORDER BY e.detected_at,e.id LIMIT 1 FOR UPDATE OF e SKIP LOCKED"
            ).fetchone()
            if event is None:
                return None
            sources = self._event_part_analyses(connection, event["id"])
            return decode(
                connection.execute(
                    "INSERT INTO motion_event_analyses(id,event_id,question,model_name,sources,status,created_at) "
                    "VALUES (%s,%s,%s,%s,%s,'running',%s) ON CONFLICT (event_id) DO NOTHING RETURNING *",
                    (
                        str(uuid.uuid4()),
                        event["id"],
                        sources[0]["question"],
                        sources[0]["model_name"],
                        encode(sources),
                        now(),
                    ),
                ).fetchone()
            )

    def finish_event_analysis(
        self,
        analysis_id: str,
        result: DataObject | None,
        error_message: str | None,
        latency_ms: int,
    ) -> None:
        with self.database.connect() as connection:
            connection.execute(
                "UPDATE motion_event_analyses SET status=%s,result=%s,error_message=%s,finished_at=%s,latency_ms=%s "
                "WHERE id=%s AND status='running'",
                (
                    "succeeded" if result is not None else "failed",
                    encode(result) if result is not None else None,
                    error_message,
                    now(),
                    latency_ms,
                    analysis_id,
                ),
            )
