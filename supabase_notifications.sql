BEGIN;

CREATE TABLE IF NOT EXISTS public.notifications (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    recipient_username TEXT NOT NULL REFERENCES public.users(username) ON DELETE CASCADE,
    actor_username TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    read_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS notifications_recipient_created_idx
    ON public.notifications (recipient_username, created_at DESC);
CREATE INDEX IF NOT EXISTS notifications_unread_idx
    ON public.notifications (recipient_username)
    WHERE read_at IS NULL;

ALTER TABLE public.notifications ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.notifications FROM PUBLIC, anon, authenticated;
GRANT SELECT ON TABLE public.notifications TO authenticated;

DROP POLICY IF EXISTS notifications_select_recipient ON public.notifications;
CREATE POLICY notifications_select_recipient ON public.notifications
    FOR SELECT TO authenticated
    USING (recipient_username = private.current_username());

CREATE OR REPLACE FUNCTION private.broadcast_public_notification(
    p_actor_username TEXT,
    p_message TEXT
)
RETURNS VOID
LANGUAGE SQL
SECURITY DEFINER
SET search_path = ''
AS $$
    INSERT INTO public.notifications (recipient_username, actor_username, message)
    SELECT auth_link.username, p_actor_username, p_message
    FROM private.user_auth_links AS auth_link
    WHERE auth_link.username <> p_actor_username
$$;

CREATE OR REPLACE FUNCTION private.notify_new_user_signup()
RETURNS TRIGGER
LANGUAGE PLPGSQL
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    IF auth.uid() IS NULL OR NEW.auth_user_id IS DISTINCT FROM auth.uid() THEN
        RETURN NEW;
    END IF;

    PERFORM private.broadcast_public_notification(
        NEW.username,
        format('%s cadastrou-se no Goal Tracker.', NEW.username)
    );
    RETURN NEW;
END
$$;

CREATE OR REPLACE FUNCTION private.notify_public_goal_activity()
RETURNS TRIGGER
LANGUAGE PLPGSQL
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_username TEXT;
    v_message TEXT;
BEGIN
    IF NEW.visibility IS DISTINCT FROM 'pública' THEN
        RETURN NEW;
    END IF;

    v_actor_username := coalesce(private.current_username(), NEW.owner);

    IF TG_OP = 'INSERT' THEN
        v_message := format('%s criou a meta pública “%s”.', v_actor_username, NEW.title);
    ELSIF OLD.visibility IS DISTINCT FROM 'pública' THEN
        v_message := format('%s tornou pública a meta “%s”.', v_actor_username, NEW.title);
    ELSIF NEW.status IS DISTINCT FROM OLD.status THEN
        v_message := format(
            '%s alterou o status da meta pública “%s” para “%s”.',
            v_actor_username,
            NEW.title,
            NEW.status
        );
    ELSIF ROW(NEW.title, NEW.description, NEW.year, NEW.score)
          IS DISTINCT FROM ROW(OLD.title, OLD.description, OLD.year, OLD.score) THEN
        v_message := format('%s editou a meta pública “%s”.', v_actor_username, NEW.title);
    ELSE
        RETURN NEW;
    END IF;

    PERFORM private.broadcast_public_notification(v_actor_username, v_message);
    RETURN NEW;
END
$$;

CREATE OR REPLACE FUNCTION private.notify_public_step_activity()
RETURNS TRIGGER
LANGUAGE PLPGSQL
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_goal_title TEXT;
    v_goal_visibility TEXT;
    v_goal_owner TEXT;
    v_actor_username TEXT;
    v_message TEXT;
BEGIN
    SELECT goal.title, goal.visibility, goal.owner
    INTO v_goal_title, v_goal_visibility, v_goal_owner
    FROM public.goals AS goal
    WHERE goal.id = NEW.goal_id;

    IF NOT FOUND OR v_goal_visibility IS DISTINCT FROM 'pública' THEN
        RETURN NEW;
    END IF;

    v_actor_username := coalesce(private.current_username(), v_goal_owner);

    IF TG_OP = 'INSERT' THEN
        v_message := format(
            '%s adicionou o step “%s” à meta pública “%s”.',
            v_actor_username,
            NEW.title,
            v_goal_title
        );
    ELSIF NEW.status IS DISTINCT FROM OLD.status THEN
        v_message := format(
            '%s alterou o status do step “%s” da meta pública “%s” para “%s”.',
            v_actor_username,
            NEW.title,
            v_goal_title,
            NEW.status
        );
    ELSIF NEW.title IS DISTINCT FROM OLD.title OR NEW.goal_id IS DISTINCT FROM OLD.goal_id THEN
        v_message := format(
            '%s editou o step “%s” da meta pública “%s”.',
            v_actor_username,
            NEW.title,
            v_goal_title
        );
    ELSE
        RETURN NEW;
    END IF;

    PERFORM private.broadcast_public_notification(v_actor_username, v_message);
    RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS user_signup_notifications ON public.users;
DROP TRIGGER IF EXISTS user_signup_notifications ON private.user_auth_links;
CREATE TRIGGER user_signup_notifications
    AFTER INSERT ON private.user_auth_links
    FOR EACH ROW EXECUTE FUNCTION private.notify_new_user_signup();

DROP TRIGGER IF EXISTS public_goal_notifications ON public.goals;
CREATE TRIGGER public_goal_notifications
    AFTER INSERT OR UPDATE ON public.goals
    FOR EACH ROW EXECUTE FUNCTION private.notify_public_goal_activity();

DROP TRIGGER IF EXISTS public_step_notifications ON public.steps;
CREATE TRIGGER public_step_notifications
    AFTER INSERT OR UPDATE ON public.steps
    FOR EACH ROW EXECUTE FUNCTION private.notify_public_step_activity();

CREATE OR REPLACE FUNCTION public.web_mark_notifications_read(p_notification_ids BIGINT[])
RETURNS VOID
LANGUAGE PLPGSQL
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_username TEXT := private.current_username();
BEGIN
    IF v_username IS NULL THEN
        RAISE EXCEPTION 'Sua conta ainda não está vinculada a um perfil.';
    END IF;

    UPDATE public.notifications
    SET read_at = now()
    WHERE recipient_username = v_username
      AND (p_notification_ids IS NULL OR id = ANY(p_notification_ids))
      AND read_at IS NULL;
END
$$;

REVOKE ALL ON FUNCTION private.broadcast_public_notification(TEXT, TEXT) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION private.notify_new_user_signup() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION private.notify_public_goal_activity() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION private.notify_public_step_activity() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.web_mark_notifications_read(BIGINT[]) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.web_mark_notifications_read(BIGINT[]) TO authenticated;

COMMIT;
