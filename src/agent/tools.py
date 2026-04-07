"""
LangChain tools for gym tracking.
"""

from datetime import datetime, timezone

from langchain_core.tools import tool
from sqlalchemy.orm import Session

from src.db.models import Routine, RoutineExercise, SessionSet, WorkoutSession


def create_tools(get_session_fn):
    """Return a list of LangChain tools bound to the given user."""

    # ------------------------------------------------------------------ helpers

    def _active_session(session: Session) -> WorkoutSession | None:
        return (
            session.query(WorkoutSession)
            .filter(WorkoutSession.completed_at.is_(None))
            .order_by(WorkoutSession.started_at.desc())
            .first()
        )

    # ------------------------------------------------------------------ tools

    @tool
    def start_workout(routine_name: str = "") -> str:
        """
        Start a new workout session. Optionally link it to an existing routine by name.
        If there is already an active session, returns a warning.
        """
        with get_session_fn() as session:
            active = _active_session(session)
            if active:
                return (
                    f"Ya tienes una sesión activa iniciada a las "
                    f"{active.started_at.strftime('%H:%M')}. "
                    "Termínala primero con finish_workout."
                )

            routine_id = None
            if routine_name:
                routine = (
                    session.query(Routine)
                    .filter(Routine.name.ilike(f"%{routine_name}%"))
                    .first()
                )
                if routine:
                    routine_id = routine.id
                else:
                    return f"No encontré una rutina llamada '{routine_name}'. Verifica el nombre o créala primero."

            workout = WorkoutSession(routine_id=routine_id)
            session.add(workout)
            session.commit()

            msg = "Sesión de entrenamiento iniciada."
            if routine_id:
                msg += f" Rutina: {routine_name}."
            return msg

    @tool
    def log_set(
        exercise_name: str,
        reps: int,
        weight_kg: float = 0.0,
        set_number: int = 0,
        notes: str = "",
    ) -> str:
        """
        Log a set for an exercise in the current active workout session.
        - exercise_name: name of the exercise (e.g. 'Press de banca')
        - reps: number of repetitions
        - weight_kg: weight used in kg (0 if bodyweight)
        - set_number: set number (auto-calculated if 0)
        - notes: optional notes for this set
        """
        with get_session_fn() as session:
            active = _active_session(session)
            if not active:
                return "No hay ninguna sesión activa. Usa start_workout para comenzar."

            if set_number == 0:
                existing_sets = (
                    session.query(SessionSet)
                    .filter(
                        SessionSet.session_id == active.id,
                        SessionSet.exercise_name.ilike(exercise_name),
                    )
                    .count()
                )
                set_number = existing_sets + 1

            s = SessionSet(
                session_id=active.id,
                exercise_name=exercise_name,
                set_number=set_number,
                reps=reps,
                weight_kg=weight_kg if weight_kg > 0 else None,
                notes=notes or None,
            )
            session.add(s)
            session.commit()

            weight_str = f"{weight_kg} kg" if weight_kg > 0 else "sin peso"
            return f"Serie {set_number} de {exercise_name}: {reps} reps × {weight_str} registrada."

    @tool
    def finish_workout(notes: str = "") -> str:
        """
        Finish the current active workout session. Optionally add notes about the session.
        Returns a summary of everything logged.
        """
        with get_session_fn() as session:
            active = _active_session(session)
            if not active:
                return "No hay ninguna sesión activa para terminar."

            active.completed_at = datetime.now(timezone.utc)
            active.notes = notes or None
            session.commit()
            session.refresh(active)

            sets = (
                session.query(SessionSet)
                .filter(SessionSet.session_id == active.id)
                .order_by(SessionSet.exercise_name, SessionSet.set_number)
                .all()
            )

            duration = active.completed_at - active.started_at
            minutes = int(duration.total_seconds() // 60)

            summary_lines = [f"Sesión completada en {minutes} minutos."]
            if sets:
                by_exercise: dict[str, list[SessionSet]] = {}
                for s in sets:
                    by_exercise.setdefault(s.exercise_name, []).append(s)

                summary_lines.append("Resumen:")
                for ex, ex_sets in by_exercise.items():
                    lines = []
                    for s in ex_sets:
                        w = f"{s.weight_kg} kg" if s.weight_kg else "peso corporal"
                        lines.append(f"  Serie {s.set_number}: {s.reps} reps × {w}")
                    summary_lines.append(f"• {ex}:\n" + "\n".join(lines))
            else:
                summary_lines.append("No se registraron series.")

            return "\n".join(summary_lines)

    @tool
    def create_routine(
        name: str,
        description: str = "",
        exercises: str = "",
    ) -> str:
        """
        Create a new workout routine.
        - name: routine name (e.g. 'Push Day')
        - description: optional description
        - exercises: comma-separated list in format 'exercise:sets:reps[:weight_kg]'
          Example: 'Press banca:4:8-12:80, Fondos:3:10, Aperturas:3:12:15'
        """
        with get_session_fn() as session:
            existing = (
                session.query(Routine).filter(Routine.name.ilike(name)).first()
            )
            if existing:
                return f"Ya existe una rutina llamada '{name}'."

            routine = Routine(
                name=name,
                description=description or None,
            )
            session.add(routine)
            session.flush()

            if exercises:
                for order, item in enumerate(exercises.split(",")):
                    parts = [p.strip() for p in item.strip().split(":")]
                    if len(parts) < 3:
                        continue
                    ex_name = parts[0]
                    try:
                        sets = int(parts[1])
                        reps = parts[2]
                        weight = float(parts[3]) if len(parts) > 3 else None
                    except (ValueError, IndexError):
                        continue

                    re = RoutineExercise(
                        routine_id=routine.id,
                        exercise_name=ex_name,
                        target_sets=sets,
                        target_reps=reps,
                        target_weight=weight,
                        order=order,
                    )
                    session.add(re)

            session.commit()
            return f"Rutina '{name}' creada exitosamente."

    @tool
    def list_routines() -> str:
        """List all routines created by the user with their exercises."""
        with get_session_fn() as session:
            routines = (
                session.query(Routine).order_by(Routine.created_at.desc()).all()
            )

            if not routines:
                return "No tienes rutinas creadas. Usa create_routine para crear una."

            lines = []
            for r in routines:
                lines.append(f"📋 {r.name}")
                if r.description:
                    lines.append(f"   {r.description}")
                for ex in r.exercises:
                    weight = f" @ {ex.target_weight} kg" if ex.target_weight else ""
                    lines.append(
                        f"   • {ex.exercise_name}: {ex.target_sets}×{ex.target_reps}{weight}"
                    )
                lines.append("")
            return "\n".join(lines).strip()

    @tool
    def get_workout_history(limit: int = 5) -> str:
        """
        Get the last N completed workout sessions with their sets.
        - limit: number of sessions to return (default 5, max 20)
        """
        limit = min(limit, 20)
        with get_session_fn() as session:
            sessions = (
                session.query(WorkoutSession)
                .filter(WorkoutSession.completed_at.isnot(None))
                .order_by(WorkoutSession.completed_at.desc())
                .limit(limit)
                .all()
            )

            if not sessions:
                return "Aún no tienes sesiones completadas."

            lines = []
            for ws in sessions:
                date = ws.completed_at.strftime("%d/%m/%Y %H:%M")
                duration = ws.completed_at - ws.started_at
                minutes = int(duration.total_seconds() // 60)
                routine_name = ws.routine.name if ws.routine else "Ad-hoc"
                lines.append(f"📅 {date} — {routine_name} ({minutes} min)")

                by_exercise: dict[str, list[SessionSet]] = {}
                for s in ws.sets:
                    by_exercise.setdefault(s.exercise_name, []).append(s)

                for ex, ex_sets in by_exercise.items():
                    set_strs = []
                    for s in ex_sets:
                        w = f"{s.weight_kg} kg" if s.weight_kg else "BW"
                        set_strs.append(f"{s.reps}×{w}")
                    lines.append(f"   • {ex}: " + ", ".join(set_strs))

                if ws.notes:
                    lines.append(f"   📝 {ws.notes}")
                lines.append("")

            return "\n".join(lines).strip()

    @tool
    def get_exercise_progress(exercise_name: str) -> str:
        """
        Show the progression history for a specific exercise across all sessions.
        Returns max weight, average reps, and session-by-session breakdown.
        """
        with get_session_fn() as session:
            sets = (
                session.query(SessionSet)
                .join(WorkoutSession)
                .filter(
                    WorkoutSession.completed_at.isnot(None),
                    SessionSet.exercise_name.ilike(f"%{exercise_name}%"),
                )
                .order_by(WorkoutSession.completed_at)
                .all()
            )

            if not sets:
                return f"No encontré registros de '{exercise_name}'."

            by_session: dict[int, list[SessionSet]] = {}
            for s in sets:
                by_session.setdefault(s.session_id, []).append(s)

            lines = [f"Progreso de {sets[0].exercise_name}:"]
            all_weights = [s.weight_kg for s in sets if s.weight_kg]

            if all_weights:
                lines.append(f"  Peso máximo: {max(all_weights)} kg")
                lines.append(f"  Peso promedio: {sum(all_weights)/len(all_weights):.1f} kg")

            lines.append("")
            for session_id, session_sets in by_session.items():
                ws = session_sets[0].session
                date = ws.completed_at.strftime("%d/%m/%Y")
                set_strs = []
                for s in sorted(session_sets, key=lambda x: x.set_number):
                    w = f"{s.weight_kg} kg" if s.weight_kg else "BW"
                    set_strs.append(f"{s.reps}×{w}")
                lines.append(f"  {date}: " + ", ".join(set_strs))

            return "\n".join(lines)

    return [
        start_workout,
        log_set,
        finish_workout,
        create_routine,
        list_routines,
        get_workout_history,
        get_exercise_progress,
    ]
