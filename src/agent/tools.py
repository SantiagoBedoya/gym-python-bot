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

    @tool
    def get_last_exercise_data(exercise_name: str) -> str:
        """
        Get the sets, reps, and weight from the most recent completed session
        where this exercise was logged. Use this before suggesting an exercise
        so the user knows what they did last time.
        """
        with get_session_fn() as session:
            sets = (
                session.query(SessionSet)
                .join(WorkoutSession)
                .filter(
                    WorkoutSession.completed_at.isnot(None),
                    SessionSet.exercise_name.ilike(f"%{exercise_name}%"),
                )
                .order_by(WorkoutSession.completed_at.desc())
                .all()
            )

            if not sets:
                return f"Sin historial previo de '{exercise_name}'."

            # Take only the most recent session
            last_session_id = sets[0].session_id
            last_session_sets = [s for s in sets if s.session_id == last_session_id]
            ws = last_session_sets[0].session
            date = ws.completed_at.strftime("%d/%m/%Y")

            lines = [f"Última sesión de {last_session_sets[0].exercise_name} ({date}):"]
            for s in sorted(last_session_sets, key=lambda x: x.set_number):
                w = f"{s.weight_kg} kg" if s.weight_kg else "peso corporal"
                lines.append(f"  Serie {s.set_number}: {s.reps} reps × {w}")
            return "\n".join(lines)

    @tool
    def save_session_report(report: str) -> str:
        """
        Save an AI-generated analysis report to the most recently completed
        workout session. Call this after finish_workout with the objective
        analysis to enable progressive overload guidance in future sessions.
        - report: structured analysis text (volume, progression, recommendations)
        """
        with get_session_fn() as session:
            last_session = (
                session.query(WorkoutSession)
                .filter(WorkoutSession.completed_at.isnot(None))
                .order_by(WorkoutSession.completed_at.desc())
                .first()
            )
            if not last_session:
                return "No hay sesiones completadas para guardar el reporte."

            last_session.report = report
            session.commit()
            return "Reporte de sesión guardado."

    @tool
    def get_routine_reports(routine_name: str, limit: int = 3) -> str:
        """
        Get the AI-generated analysis reports from past sessions of a specific
        routine. Use this when starting a session to review prior performance
        and guide progressive overload recommendations.
        - routine_name: name of the routine
        - limit: number of past reports to retrieve (default 3)
        """
        limit = min(limit, 5)
        with get_session_fn() as session:
            sessions = (
                session.query(WorkoutSession)
                .join(Routine)
                .filter(
                    Routine.name.ilike(f"%{routine_name}%"),
                    WorkoutSession.completed_at.isnot(None),
                    WorkoutSession.report.isnot(None),
                )
                .order_by(WorkoutSession.completed_at.desc())
                .limit(limit)
                .all()
            )

            if not sessions:
                return f"No hay reportes previos para la rutina '{routine_name}'."

            lines = []
            for ws in sessions:
                date = ws.completed_at.strftime("%d/%m/%Y")
                lines.append(f"--- Sesión {date} ---")
                lines.append(ws.report)
                lines.append("")
            return "\n".join(lines).strip()

    @tool
    def add_exercise_to_routine(
        routine_name: str,
        exercise_name: str,
        target_sets: int,
        target_reps: str,
        target_weight: float = 0.0,
    ) -> str:
        """
        Add a new exercise to an existing routine.
        - routine_name: name of the routine
        - exercise_name: name of the exercise to add
        - target_sets: number of sets
        - target_reps: rep range (e.g. '8-12' or '10')
        - target_weight: target weight in kg (0 if bodyweight)
        """
        with get_session_fn() as session:
            routine = (
                session.query(Routine)
                .filter(Routine.name.ilike(f"%{routine_name}%"))
                .first()
            )
            if not routine:
                return f"No encontré una rutina llamada '{routine_name}'."

            already = any(
                ex.exercise_name.lower() == exercise_name.lower()
                for ex in routine.exercises
            )
            if already:
                return f"'{exercise_name}' ya existe en la rutina '{routine.name}'. Usa update_routine_exercise para modificarlo."

            order = len(routine.exercises)
            re = RoutineExercise(
                routine_id=routine.id,
                exercise_name=exercise_name,
                target_sets=target_sets,
                target_reps=target_reps,
                target_weight=target_weight if target_weight > 0 else None,
                order=order,
            )
            session.add(re)
            session.commit()
            return f"'{exercise_name}' agregado a la rutina '{routine.name}'."

    @tool
    def update_routine_exercise(
        routine_name: str,
        exercise_name: str,
        target_sets: int = 0,
        target_reps: str = "",
        target_weight: float = -1.0,
    ) -> str:
        """
        Update an existing exercise in a routine.
        Only the fields provided (non-default) will be updated.
        - routine_name: name of the routine
        - exercise_name: name of the exercise to update
        - target_sets: new number of sets (0 = no change)
        - target_reps: new rep range e.g. '8-12' (empty = no change)
        - target_weight: new target weight in kg (-1 = no change, 0 = bodyweight)
        """
        with get_session_fn() as session:
            routine = (
                session.query(Routine)
                .filter(Routine.name.ilike(f"%{routine_name}%"))
                .first()
            )
            if not routine:
                return f"No encontré una rutina llamada '{routine_name}'."

            exercise = next(
                (
                    ex
                    for ex in routine.exercises
                    if ex.exercise_name.lower() == exercise_name.lower()
                ),
                None,
            )
            if not exercise:
                return f"No encontré '{exercise_name}' en la rutina '{routine.name}'."

            if target_sets > 0:
                exercise.target_sets = target_sets
            if target_reps:
                exercise.target_reps = target_reps
            if target_weight >= 0:
                exercise.target_weight = target_weight if target_weight > 0 else None

            session.commit()
            weight_str = f" @ {exercise.target_weight} kg" if exercise.target_weight else ""
            return (
                f"'{exercise.exercise_name}' actualizado: "
                f"{exercise.target_sets}×{exercise.target_reps}{weight_str}."
            )

    @tool
    def get_routine_exercises(routine_name: str) -> str:
        """
        Get all exercises in a routine in order. Use this to know what exercise
        comes next during a workout session.
        - routine_name: name of the routine
        """
        with get_session_fn() as session:
            routine = (
                session.query(Routine)
                .filter(Routine.name.ilike(f"%{routine_name}%"))
                .first()
            )
            if not routine:
                return f"No encontré una rutina llamada '{routine_name}'."

            if not routine.exercises:
                return f"La rutina '{routine.name}' no tiene ejercicios."

            lines = []
            for ex in sorted(routine.exercises, key=lambda x: x.order):
                weight = f" @ {ex.target_weight} kg" if ex.target_weight else ""
                lines.append(f"{ex.order + 1}. {ex.exercise_name}: {ex.target_sets}×{ex.target_reps}{weight}")
            return "\n".join(lines)

    @tool
    def get_next_exercise(routine_name: str, current_exercise: str = "") -> str:
        """
        Get the next exercise in a routine after the current one.
        If current_exercise is empty, returns the first exercise.
        Returns empty string if there is no next exercise.
        - routine_name: name of the routine
        - current_exercise: name of the exercise just completed (empty = first exercise)
        """
        with get_session_fn() as session:
            routine = (
                session.query(Routine)
                .filter(Routine.name.ilike(f"%{routine_name}%"))
                .first()
            )
            if not routine:
                return ""

            exercises = sorted(routine.exercises, key=lambda x: x.order)
            if not current_exercise:
                return exercises[0].exercise_name if exercises else ""

            idx = next(
                (
                    i
                    for i, ex in enumerate(exercises)
                    if ex.exercise_name.lower() == current_exercise.lower()
                ),
                -1,
            )
            next_idx = idx + 1
            return exercises[next_idx].exercise_name if next_idx < len(exercises) else ""

    @tool
    def remove_exercise_from_routine(routine_name: str, exercise_name: str) -> str:
        """
        Remove an exercise from a routine.
        - routine_name: name of the routine
        - exercise_name: name of the exercise to remove
        """
        with get_session_fn() as session:
            routine = (
                session.query(Routine)
                .filter(Routine.name.ilike(f"%{routine_name}%"))
                .first()
            )
            if not routine:
                return f"No encontré una rutina llamada '{routine_name}'."

            exercise = next(
                (
                    ex
                    for ex in routine.exercises
                    if ex.exercise_name.lower() == exercise_name.lower()
                ),
                None,
            )
            if not exercise:
                return f"No encontré '{exercise_name}' en la rutina '{routine.name}'."

            session.delete(exercise)
            session.commit()
            return f"'{exercise_name}' eliminado de la rutina '{routine.name}'."

    return [
        start_workout,
        log_set,
        finish_workout,
        create_routine,
        list_routines,
        get_workout_history,
        get_exercise_progress,
        get_last_exercise_data,
        save_session_report,
        get_routine_reports,
        get_routine_exercises,
        get_next_exercise,
        add_exercise_to_routine,
        update_routine_exercise,
        remove_exercise_from_routine,
    ]
