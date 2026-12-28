BEGIN;

CREATE SCHEMA IF NOT EXISTS private;
REVOKE ALL ON SCHEMA private FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SCHEMA private TO authenticated;

CREATE TABLE IF NOT EXISTS private.user_auth_links (
    username TEXT PRIMARY KEY REFERENCES public.users(username) ON DELETE CASCADE,
    auth_user_id UUID NOT NULL UNIQUE REFERENCES auth.users(id) ON DELETE CASCADE
);
ALTER TABLE private.user_auth_links ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE private.user_auth_links FROM PUBLIC, anon, authenticated;

CREATE OR REPLACE FUNCTION private.current_username()
RETURNS TEXT
LANGUAGE SQL
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT link.username
    FROM private.user_auth_links AS link
    WHERE link.auth_user_id = (SELECT auth.uid())
$$;

CREATE OR REPLACE FUNCTION private.can_manage_goal(p_goal_id BIGINT)
RETURNS BOOLEAN
LANGUAGE SQL
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.goals AS goal
        WHERE goal.id = p_goal_id
          AND (
              goal.owner = private.current_username()
              OR EXISTS (
                  SELECT 1
                  FROM public.goal_owners AS goal_owner
                  WHERE goal_owner.goal_id = goal.id
                    AND goal_owner.username = private.current_username()
              )
          )
    )
$$;

CREATE OR REPLACE FUNCTION private.can_view_goal(p_goal_id BIGINT)
RETURNS BOOLEAN
LANGUAGE SQL
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.goals AS goal
        WHERE goal.id = p_goal_id
          AND (
              goal.visibility = 'pública'
              OR private.can_manage_goal(goal.id)
          )
    )
$$;

CREATE OR REPLACE FUNCTION private.can_view_target(p_target_type TEXT, p_target_id BIGINT)
RETURNS BOOLEAN
LANGUAGE SQL
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT CASE p_target_type
        WHEN 'goal' THEN private.can_view_goal(p_target_id)
        WHEN 'step' THEN EXISTS (
            SELECT 1
            FROM public.steps AS step
            WHERE step.id = p_target_id
              AND private.can_view_goal(step.goal_id)
        )
        ELSE FALSE
    END
$$;

CREATE OR REPLACE FUNCTION public.my_profile()
RETURNS TABLE(username TEXT, age INTEGER, avatar TEXT)
LANGUAGE SQL
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT user_profile.username, user_profile.age, user_profile.avatar
    FROM public.users AS user_profile
    JOIN private.user_auth_links AS link USING (username)
    WHERE link.auth_user_id = (SELECT auth.uid())
$$;

CREATE OR REPLACE FUNCTION public.create_profile(
    p_username TEXT,
    p_age INTEGER,
    p_avatar TEXT
)
RETURNS TABLE(username TEXT, age INTEGER, avatar TEXT)
LANGUAGE PLPGSQL
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_username TEXT := btrim(p_username);
BEGIN
    IF auth.uid() IS NULL THEN
        RAISE EXCEPTION 'Entre na sua conta antes de criar um perfil.';
    END IF;
    IF private.current_username() IS NOT NULL THEN
        RAISE EXCEPTION 'Sua conta já está vinculada a um perfil.';
    END IF;
    IF v_username IS NULL OR length(v_username) NOT BETWEEN 1 AND 50
       OR v_username ~ '[[:cntrl:]]' THEN
        RAISE EXCEPTION 'Informe um username válido de até 50 caracteres.';
    END IF;
    IF p_age IS NULL OR p_age NOT BETWEEN 0 AND 120 THEN
        RAISE EXCEPTION 'Informe uma idade entre 0 e 120.';
    END IF;
    IF p_avatar IS NULL OR p_avatar !~ '^avatar-(?:[1-9]|[12][0-9]|3[0-3])\.svg$' THEN
        RAISE EXCEPTION 'Selecione um avatar disponível.';
    END IF;
    IF EXISTS (SELECT 1 FROM public.users AS user_profile WHERE user_profile.username = v_username) THEN
        RAISE EXCEPTION 'Esse username já existe. Solicite ao administrador a vinculação da sua conta ao perfil existente.';
    END IF;

    INSERT INTO public.users AS user_profile(username, age, avatar)
    VALUES (v_username, p_age, p_avatar);
    INSERT INTO private.user_auth_links(username, auth_user_id)
    VALUES (v_username, (SELECT auth.uid()));

    RETURN QUERY
    SELECT user_profile.username, user_profile.age, user_profile.avatar
    FROM public.users AS user_profile
    WHERE user_profile.username = v_username;
END
$$;

CREATE OR REPLACE FUNCTION public.update_my_profile(
    p_age INTEGER,
    p_avatar TEXT
)
RETURNS TABLE(username TEXT, age INTEGER, avatar TEXT)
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
    IF p_age IS NULL OR p_age NOT BETWEEN 0 AND 120 THEN
        RAISE EXCEPTION 'Informe uma idade entre 0 e 120.';
    END IF;
    IF p_avatar IS NULL OR p_avatar !~ '^avatar-(?:[1-9]|[12][0-9]|3[0-3])\.svg$' THEN
        RAISE EXCEPTION 'Selecione um avatar disponível.';
    END IF;

    UPDATE public.users AS user_profile
    SET age = p_age, avatar = p_avatar
    WHERE user_profile.username = v_username;

    RETURN QUERY
    SELECT user_profile.username, user_profile.age, user_profile.avatar
    FROM public.users AS user_profile
    WHERE user_profile.username = v_username;
END
$$;

CREATE OR REPLACE FUNCTION public.web_create_goal(
    p_title TEXT,
    p_description TEXT,
    p_year INTEGER,
    p_status TEXT,
    p_visibility TEXT,
    p_score INTEGER,
    p_coowners TEXT[] DEFAULT ARRAY[]::TEXT[]
)
RETURNS BIGINT
LANGUAGE PLPGSQL
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_username TEXT := private.current_username();
    v_coowners TEXT[];
    v_goal_id BIGINT;
BEGIN
    IF v_username IS NULL THEN
        RAISE EXCEPTION 'Sua conta ainda não está vinculada a um perfil.';
    END IF;
    IF p_title IS NULL OR length(btrim(p_title)) NOT BETWEEN 1 AND 200
       OR length(coalesce(p_description, '')) > 2000
       OR p_year IS NULL OR p_year NOT BETWEEN 1 AND 9999
       OR p_status IS NULL OR p_status NOT IN ('Não realizado', 'Realizado')
       OR p_visibility IS NULL OR p_visibility NOT IN ('pública', 'privada')
       OR p_score IS NULL THEN
        RAISE EXCEPTION 'Confira os dados da meta.';
    END IF;

    SELECT coalesce(array_agg(DISTINCT btrim(name)), ARRAY[]::TEXT[])
    INTO v_coowners
    FROM unnest(coalesce(p_coowners, ARRAY[]::TEXT[])) AS names(name)
    WHERE btrim(name) <> '' AND btrim(name) <> v_username;

    IF p_visibility = 'privada' AND cardinality(v_coowners) > 0 THEN
        RAISE EXCEPTION 'Somente metas públicas podem ser compartilhadas.';
    END IF;
    IF cardinality(v_coowners) > 0 AND (
        SELECT count(DISTINCT user_profile.username)
        FROM public.users AS user_profile
        WHERE user_profile.username = ANY(v_coowners)
    ) <> cardinality(v_coowners) THEN
        RAISE EXCEPTION 'Selecione apenas usuários existentes.';
    END IF;

    INSERT INTO public.goals(owner, title, description, year, status, visibility, score)
    VALUES (v_username, btrim(p_title), coalesce(p_description, ''), p_year, p_status, p_visibility, p_score)
    RETURNING id INTO v_goal_id;

    INSERT INTO public.goal_owners(goal_id, username)
    SELECT v_goal_id, owner_name
    FROM unnest(ARRAY[v_username] || v_coowners) AS owner_name
    ON CONFLICT (goal_id, username) DO NOTHING;

    RETURN v_goal_id;
END
$$;

CREATE OR REPLACE FUNCTION public.web_update_goal(
    p_goal_id BIGINT,
    p_title TEXT,
    p_description TEXT,
    p_year INTEGER,
    p_status TEXT,
    p_visibility TEXT,
    p_score INTEGER,
    p_coowners TEXT[] DEFAULT ARRAY[]::TEXT[]
)
RETURNS VOID
LANGUAGE PLPGSQL
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_username TEXT := private.current_username();
    v_original_owner TEXT;
    v_coowners TEXT[];
    v_desired_owners TEXT[];
BEGIN
    SELECT goal.owner INTO v_original_owner
    FROM public.goals AS goal
    WHERE goal.id = p_goal_id;
    IF NOT FOUND OR NOT private.can_manage_goal(p_goal_id) THEN
        RAISE EXCEPTION 'Meta não encontrada ou sem permissão.';
    END IF;
    IF p_title IS NULL OR length(btrim(p_title)) NOT BETWEEN 1 AND 200
       OR length(coalesce(p_description, '')) > 2000
       OR p_year IS NULL OR p_year NOT BETWEEN 1 AND 9999
       OR p_status IS NULL OR p_status NOT IN ('Não realizado', 'Realizado')
       OR p_visibility IS NULL OR p_visibility NOT IN ('pública', 'privada')
       OR p_score IS NULL THEN
        RAISE EXCEPTION 'Confira os dados da meta.';
    END IF;

    SELECT coalesce(array_agg(DISTINCT btrim(name)), ARRAY[]::TEXT[])
    INTO v_coowners
    FROM unnest(coalesce(p_coowners, ARRAY[]::TEXT[])) AS names(name)
    WHERE btrim(name) <> '' AND btrim(name) <> v_username
      AND btrim(name) <> v_original_owner;

    IF p_visibility = 'privada' AND (
        v_original_owner <> v_username OR cardinality(v_coowners) > 0
    ) THEN
        RAISE EXCEPTION 'Uma meta só pode ser privada quando você é seu responsável original e não há co-proprietários.';
    END IF;
    IF cardinality(v_coowners) > 0 AND (
        SELECT count(DISTINCT user_profile.username)
        FROM public.users AS user_profile
        WHERE user_profile.username = ANY(v_coowners)
    ) <> cardinality(v_coowners) THEN
        RAISE EXCEPTION 'Selecione apenas usuários existentes.';
    END IF;

    v_desired_owners := ARRAY(
        SELECT DISTINCT owner_name
        FROM unnest(ARRAY[v_username, v_original_owner] || v_coowners) AS owners(owner_name)
    );

    UPDATE public.goals AS goal
    SET title = btrim(p_title),
        description = coalesce(p_description, ''),
        year = p_year,
        status = p_status,
        visibility = p_visibility,
        score = p_score
    WHERE goal.id = p_goal_id;

    DELETE FROM public.goal_owners AS goal_owner
    WHERE goal_owner.goal_id = p_goal_id
      AND goal_owner.username <> v_original_owner
      AND NOT (goal_owner.username = ANY(v_desired_owners));

    INSERT INTO public.goal_owners(goal_id, username)
    SELECT p_goal_id, owner_name
    FROM unnest(v_desired_owners) AS owners(owner_name)
    ON CONFLICT (goal_id, username) DO NOTHING;
END
$$;

CREATE OR REPLACE FUNCTION public.web_delete_goal(p_goal_id BIGINT)
RETURNS VOID
LANGUAGE PLPGSQL
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    IF NOT private.can_manage_goal(p_goal_id) THEN
        RAISE EXCEPTION 'Meta não encontrada ou sem permissão.';
    END IF;

    DELETE FROM public.likes
    WHERE (target_type = 'goal' AND target_id = p_goal_id)
       OR (target_type = 'step' AND target_id IN (
            SELECT step.id FROM public.steps AS step WHERE step.goal_id = p_goal_id
       ));
    DELETE FROM public.comments
    WHERE (target_type = 'goal' AND target_id = p_goal_id)
       OR (target_type = 'step' AND target_id IN (
            SELECT step.id FROM public.steps AS step WHERE step.goal_id = p_goal_id
       ));
    DELETE FROM public.goals WHERE id = p_goal_id;
END
$$;

CREATE OR REPLACE FUNCTION public.web_toggle_goal_status(p_goal_id BIGINT)
RETURNS VOID
LANGUAGE PLPGSQL
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_status TEXT;
BEGIN
    SELECT goal.status INTO v_status
    FROM public.goals AS goal
    WHERE goal.id = p_goal_id;
    IF NOT FOUND OR NOT private.can_manage_goal(p_goal_id) THEN
        RAISE EXCEPTION 'Meta não encontrada ou sem permissão.';
    END IF;
    IF v_status IS NULL OR v_status NOT IN ('Não realizado', 'Realizado') THEN
        RAISE EXCEPTION 'O status atual da meta é inválido.';
    END IF;

    UPDATE public.goals
    SET status = CASE v_status
        WHEN 'Não realizado' THEN 'Realizado'
        ELSE 'Não realizado'
    END
    WHERE id = p_goal_id;
END
$$;

CREATE OR REPLACE FUNCTION public.web_save_step(
    p_goal_id BIGINT,
    p_step_id BIGINT,
    p_title TEXT,
    p_status TEXT
)
RETURNS VOID
LANGUAGE PLPGSQL
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_goal_id BIGINT := p_goal_id;
BEGIN
    IF NOT private.can_manage_goal(v_goal_id) THEN
        RAISE EXCEPTION 'Meta não encontrada ou sem permissão.';
    END IF;
    IF p_title IS NULL OR length(btrim(p_title)) NOT BETWEEN 1 AND 200
       OR p_status IS NULL OR p_status NOT IN ('Não iniciado', 'Em andamento', 'Feito') THEN
        RAISE EXCEPTION 'Confira o nome e o status do step.';
    END IF;

    IF p_step_id IS NULL THEN
        INSERT INTO public.steps(goal_id, title, status)
        VALUES (v_goal_id, btrim(p_title), p_status);
    ELSE
        SELECT step.goal_id INTO v_goal_id
        FROM public.steps AS step
        WHERE step.id = p_step_id;
        IF NOT FOUND OR v_goal_id <> p_goal_id
           OR NOT private.can_manage_goal(v_goal_id) THEN
            RAISE EXCEPTION 'Step não encontrado ou sem permissão.';
        END IF;
        UPDATE public.steps AS step
        SET title = btrim(p_title), status = p_status
        WHERE step.id = p_step_id;
    END IF;

    IF EXISTS (SELECT 1 FROM public.steps AS step WHERE step.goal_id = v_goal_id)
       AND NOT EXISTS (
           SELECT 1 FROM public.steps AS step
           WHERE step.goal_id = v_goal_id AND step.status <> 'Feito'
       ) THEN
        UPDATE public.goals SET status = 'Realizado' WHERE id = v_goal_id;
    END IF;
END
$$;

CREATE OR REPLACE FUNCTION public.web_delete_step(p_step_id BIGINT)
RETURNS VOID
LANGUAGE PLPGSQL
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_goal_id BIGINT;
BEGIN
    SELECT step.goal_id INTO v_goal_id
    FROM public.steps AS step
    WHERE step.id = p_step_id;
    IF NOT FOUND OR NOT private.can_manage_goal(v_goal_id) THEN
        RAISE EXCEPTION 'Step não encontrado ou sem permissão.';
    END IF;

    DELETE FROM public.likes WHERE target_type = 'step' AND target_id = p_step_id;
    DELETE FROM public.comments WHERE target_type = 'step' AND target_id = p_step_id;
    DELETE FROM public.steps WHERE id = p_step_id;

    IF EXISTS (SELECT 1 FROM public.steps AS step WHERE step.goal_id = v_goal_id)
       AND NOT EXISTS (
           SELECT 1 FROM public.steps AS step
           WHERE step.goal_id = v_goal_id AND step.status <> 'Feito'
       ) THEN
        UPDATE public.goals SET status = 'Realizado' WHERE id = v_goal_id;
    END IF;
END
$$;

GRANT EXECUTE ON FUNCTION private.current_username() TO authenticated;
GRANT EXECUTE ON FUNCTION private.can_manage_goal(BIGINT) TO authenticated;
GRANT EXECUTE ON FUNCTION private.can_view_goal(BIGINT) TO authenticated;
GRANT EXECUTE ON FUNCTION private.can_view_target(TEXT, BIGINT) TO authenticated;

REVOKE ALL ON FUNCTION public.my_profile() FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.create_profile(TEXT, INTEGER, TEXT) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.update_my_profile(INTEGER, TEXT) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.web_create_goal(TEXT, TEXT, INTEGER, TEXT, TEXT, INTEGER, TEXT[]) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.web_update_goal(BIGINT, TEXT, TEXT, INTEGER, TEXT, TEXT, INTEGER, TEXT[]) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.web_delete_goal(BIGINT) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.web_toggle_goal_status(BIGINT) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.web_save_step(BIGINT, BIGINT, TEXT, TEXT) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.web_delete_step(BIGINT) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.my_profile() TO authenticated;
GRANT EXECUTE ON FUNCTION public.create_profile(TEXT, INTEGER, TEXT) TO authenticated;
GRANT EXECUTE ON FUNCTION public.update_my_profile(INTEGER, TEXT) TO authenticated;
GRANT EXECUTE ON FUNCTION public.web_create_goal(TEXT, TEXT, INTEGER, TEXT, TEXT, INTEGER, TEXT[]) TO authenticated;
GRANT EXECUTE ON FUNCTION public.web_update_goal(BIGINT, TEXT, TEXT, INTEGER, TEXT, TEXT, INTEGER, TEXT[]) TO authenticated;
GRANT EXECUTE ON FUNCTION public.web_delete_goal(BIGINT) TO authenticated;
GRANT EXECUTE ON FUNCTION public.web_toggle_goal_status(BIGINT) TO authenticated;
GRANT EXECUTE ON FUNCTION public.web_save_step(BIGINT, BIGINT, TEXT, TEXT) TO authenticated;
GRANT EXECUTE ON FUNCTION public.web_delete_step(BIGINT) TO authenticated;

ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.pending_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.goals ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.goal_owners ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.steps ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.likes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.comments ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.users, public.sessions, public.pending_profiles,
    public.goals, public.goal_owners, public.steps, public.likes, public.comments
FROM PUBLIC, anon, authenticated;
GRANT SELECT ON TABLE public.users TO authenticated;
GRANT SELECT ON TABLE public.goals, public.goal_owners, public.steps,
    public.likes, public.comments TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.likes TO authenticated;
GRANT SELECT, INSERT ON TABLE public.comments TO authenticated;
GRANT USAGE, SELECT ON SEQUENCE public.likes_id_seq, public.comments_id_seq TO authenticated;

DROP POLICY IF EXISTS static_frontend_users_read ON public.users;
CREATE POLICY static_frontend_users_read ON public.users
    FOR SELECT TO authenticated USING (TRUE);

DROP POLICY IF EXISTS static_frontend_sessions_block ON public.sessions;
DROP POLICY IF EXISTS static_frontend_pending_profiles_block ON public.pending_profiles;

DROP POLICY IF EXISTS static_frontend_goals_read ON public.goals;
CREATE POLICY static_frontend_goals_read ON public.goals
    FOR SELECT TO authenticated USING (private.can_view_goal(id));

DROP POLICY IF EXISTS static_frontend_goal_owners_read ON public.goal_owners;
CREATE POLICY static_frontend_goal_owners_read ON public.goal_owners
    FOR SELECT TO authenticated USING (private.can_view_goal(goal_id));

DROP POLICY IF EXISTS static_frontend_steps_read ON public.steps;
CREATE POLICY static_frontend_steps_read ON public.steps
    FOR SELECT TO authenticated USING (private.can_view_goal(goal_id));

DROP POLICY IF EXISTS static_frontend_likes_read ON public.likes;
CREATE POLICY static_frontend_likes_read ON public.likes
    FOR SELECT TO authenticated USING (private.can_view_target(target_type, target_id));
DROP POLICY IF EXISTS static_frontend_likes_insert ON public.likes;
CREATE POLICY static_frontend_likes_insert ON public.likes
    FOR INSERT TO authenticated
    WITH CHECK (
        username = private.current_username()
        AND target_type IN ('goal', 'step')
        AND reaction IN ('❤️', '👍')
        AND private.can_view_target(target_type, target_id)
    );
DROP POLICY IF EXISTS static_frontend_likes_update ON public.likes;
CREATE POLICY static_frontend_likes_update ON public.likes
    FOR UPDATE TO authenticated
    USING (
        username = private.current_username()
        AND private.can_view_target(target_type, target_id)
    )
    WITH CHECK (
        username = private.current_username()
        AND target_type IN ('goal', 'step')
        AND reaction IN ('❤️', '👍')
        AND private.can_view_target(target_type, target_id)
    );
DROP POLICY IF EXISTS static_frontend_likes_delete ON public.likes;
CREATE POLICY static_frontend_likes_delete ON public.likes
    FOR DELETE TO authenticated
    USING (
        username = private.current_username()
        AND private.can_view_target(target_type, target_id)
    );

DROP POLICY IF EXISTS static_frontend_comments_read ON public.comments;
CREATE POLICY static_frontend_comments_read ON public.comments
    FOR SELECT TO authenticated USING (private.can_view_target(target_type, target_id));
DROP POLICY IF EXISTS static_frontend_comments_insert ON public.comments;
CREATE POLICY static_frontend_comments_insert ON public.comments
    FOR INSERT TO authenticated
    WITH CHECK (
        username = private.current_username()
        AND char_length(btrim(text)) BETWEEN 1 AND 500
        AND private.can_view_target(target_type, target_id)
    );

COMMIT;
