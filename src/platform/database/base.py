"""
Declarative base for the BuildSphere PLATFORM database.

This is a distinct database from any Prisma schema an application build
generates — Prisma schemas belong to the generated APPLICATIONS the AI
service produces; this is the database the BuildSphere platform itself
(users, organizations, projects, plugins, jobs, ...) runs on.
"""
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
