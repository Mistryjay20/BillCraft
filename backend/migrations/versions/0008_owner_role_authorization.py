"""Enforce Owner authority and the active-Owner invariant.

This migration is intentionally forward-only in use: it must be reviewed and
applied separately after deployment planning. It does not change RLS policies.
"""

from alembic import op
import sqlalchemy as sa


revision = "0008_owner_role_authorization"
down_revision = "0007_phase10_billcraft_app_rls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_check_constraint(
        "ck_organization_users_role",
        "organization_users",
        "role IN ('Owner', 'Admin', 'Staff', 'Viewer')",
        schema="public",
    )

    op.execute(sa.text("""
        CREATE OR REPLACE FUNCTION app_security.enforce_org_membership_owner()
        RETURNS trigger
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $$
        DECLARE
            target_org uuid;
            actor_id uuid;
            actor_role text;
            owner_count integer;
            member_count integer;
            target_active boolean;
            old_active boolean := false;
            projected_owners integer;
        BEGIN
            IF TG_OP = 'DELETE' THEN
                target_org := OLD.organization_id;
            ELSE
                target_org := NEW.organization_id;
            END IF;
            actor_id := app_security.current_user_id();

            IF target_org IS NULL OR actor_id IS NULL
               OR app_security.current_org_id() IS DISTINCT FROM target_org
               OR app_security.context_mode() NOT IN ('tenant', 'auth') THEN
                RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Organization membership context is required.';
            END IF;

            PERFORM 1 FROM public.organizations WHERE id = target_org FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Organization membership context is invalid.';
            END IF;

            IF TG_OP = 'UPDATE' THEN
                IF NEW.organization_id IS DISTINCT FROM OLD.organization_id
                   OR NEW.user_id IS DISTINCT FROM OLD.user_id THEN
                    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Membership identity cannot be changed.';
                END IF;
            END IF;

            IF TG_OP = 'INSERT' THEN
                SELECT count(*) INTO owner_count
                FROM public.organization_users ou
                JOIN public.users u ON u.id = ou.user_id
                WHERE ou.organization_id = target_org AND ou.role = 'Owner' AND u.is_active;

                SELECT count(*) INTO member_count
                FROM public.organization_users ou
                WHERE ou.organization_id = target_org;

                SELECT u.is_active INTO target_active
                FROM public.users u WHERE u.id = NEW.user_id;
                IF target_active IS NULL OR (NEW.role = 'Owner' AND NOT target_active) THEN
                    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Membership target is invalid.';
                END IF;

                -- Registration and explicit organization creation bootstrap their first Owner.
                IF owner_count = 0 AND member_count = 0
                   AND NEW.role = 'Owner' AND NEW.user_id = actor_id THEN
                    RETURN NEW;
                END IF;

                SELECT ou.role INTO actor_role
                FROM public.organization_users ou
                JOIN public.users u ON u.id = ou.user_id
                WHERE ou.organization_id = target_org
                  AND ou.user_id = actor_id AND u.is_active;
                IF actor_role NOT IN ('Owner', 'Admin') OR actor_role IS NULL THEN
                    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Active membership manager is required.';
                END IF;
                IF NEW.role = 'Owner' AND actor_role <> 'Owner' THEN
                    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Only an Owner can grant Owner access.';
                END IF;
                RETURN NEW;
            END IF;

            SELECT ou.role INTO actor_role
            FROM public.organization_users ou
            JOIN public.users u ON u.id = ou.user_id
            WHERE ou.organization_id = target_org
              AND ou.user_id = actor_id AND u.is_active;
            IF actor_role NOT IN ('Owner', 'Admin') OR actor_role IS NULL THEN
                RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Active membership manager is required.';
            END IF;

            IF OLD.role = 'Owner' AND actor_role <> 'Owner' THEN
                RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Only another Owner can manage an Owner role.';
            END IF;
            IF TG_OP = 'UPDATE' THEN
                IF NEW.role = 'Owner' AND actor_role <> 'Owner' THEN
                    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Only an Owner can grant Owner access.';
                END IF;
            END IF;

            SELECT count(*) INTO owner_count
            FROM public.organization_users ou
            JOIN public.users u ON u.id = ou.user_id
            WHERE ou.organization_id = target_org AND ou.role = 'Owner' AND u.is_active;

            SELECT u.is_active INTO old_active
            FROM public.users u WHERE u.id = OLD.user_id;
            projected_owners := owner_count;
            IF OLD.role = 'Owner' AND COALESCE(old_active, false) THEN
                projected_owners := projected_owners - 1;
            END IF;

            IF TG_OP = 'UPDATE' THEN
                SELECT u.is_active INTO target_active
                FROM public.users u WHERE u.id = NEW.user_id;
                IF target_active IS NULL OR (NEW.role = 'Owner' AND NOT target_active) THEN
                    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Membership target is invalid.';
                END IF;
                IF NEW.role = 'Owner' AND target_active THEN
                    projected_owners := projected_owners + 1;
                END IF;
            END IF;

            IF projected_owners < 1 THEN
                RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Organization must retain an active Owner.';
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $$;
    """))
    op.execute(sa.text("""
        CREATE TRIGGER trg_organization_users_owner_guard
        BEFORE INSERT OR UPDATE OR DELETE ON public.organization_users
        FOR EACH ROW EXECUTE FUNCTION app_security.enforce_org_membership_owner()
    """))
    op.execute(sa.text("REVOKE ALL ON FUNCTION app_security.enforce_org_membership_owner() FROM PUBLIC"))
    op.execute(sa.text("REVOKE ALL ON FUNCTION app_security.enforce_org_membership_owner() FROM billcraft_app"))

    op.execute(sa.text("""
        CREATE OR REPLACE FUNCTION app_security.prevent_last_owner_deactivation()
        RETURNS trigger
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $$
        DECLARE
            actor_id uuid;
            context_org uuid;
            actor_role text;
            affected_org record;
            owner_count integer;
        BEGIN
            IF OLD.is_active AND NOT NEW.is_active THEN
                actor_id := app_security.current_user_id();
                context_org := app_security.current_org_id();
                IF actor_id IS NULL OR context_org IS NULL
                   OR app_security.context_mode() NOT IN ('tenant', 'auth') THEN
                    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'User deactivation context is required.';
                END IF;

                SELECT ou.role INTO actor_role
                FROM public.organization_users ou
                JOIN public.users actor_user ON actor_user.id = ou.user_id
                WHERE ou.organization_id = context_org
                  AND ou.user_id = actor_id AND actor_user.is_active;
                IF actor_role NOT IN ('Owner', 'Admin') OR actor_role IS NULL THEN
                    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Active organization manager is required.';
                END IF;

                FOR affected_org IN
                    SELECT DISTINCT ou.organization_id
                    FROM public.organization_users ou
                    WHERE ou.user_id = OLD.id AND ou.role = 'Owner'
                    ORDER BY ou.organization_id
                LOOP
                    PERFORM 1 FROM public.organizations
                    WHERE id = affected_org.organization_id FOR UPDATE;

                    SELECT count(*) INTO owner_count
                    FROM public.organization_users ou
                    JOIN public.users u ON u.id = ou.user_id
                    WHERE ou.organization_id = affected_org.organization_id
                      AND ou.role = 'Owner' AND u.is_active;
                    IF owner_count <= 1 THEN
                        RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Organization must retain an active Owner.';
                    END IF;
                END LOOP;
            END IF;
            RETURN NEW;
        END;
        $$;
    """))
    op.execute(sa.text("""
        CREATE TRIGGER trg_users_owner_deactivation_guard
        BEFORE UPDATE OF is_active ON public.users
        FOR EACH ROW EXECUTE FUNCTION app_security.prevent_last_owner_deactivation()
    """))
    op.execute(sa.text("REVOKE ALL ON FUNCTION app_security.prevent_last_owner_deactivation() FROM PUBLIC"))
    op.execute(sa.text("REVOKE ALL ON FUNCTION app_security.prevent_last_owner_deactivation() FROM billcraft_app"))


def downgrade() -> None:
    op.execute(sa.text("DROP TRIGGER IF EXISTS trg_users_owner_deactivation_guard ON public.users"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS app_security.prevent_last_owner_deactivation()"))
    op.execute(sa.text("DROP TRIGGER IF EXISTS trg_organization_users_owner_guard ON public.organization_users"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS app_security.enforce_org_membership_owner()"))
    op.drop_constraint(
        "ck_organization_users_role",
        "organization_users",
        schema="public",
        type_="check",
    )
