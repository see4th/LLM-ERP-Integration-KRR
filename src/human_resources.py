"""Human resources: staff and pay per department. The data has no names."""

from __future__ import annotations

import pandas as pd

HOURS_PER_YEAR = 2080  # 52 weeks of 40 hours
# The wages of these departments are already part of the product cost.
PRODUCTION_DEPARTMENTS = ("Production", "Production Control")


def by_department(employees: pd.DataFrame) -> pd.DataFrame:
    """Return staff, average pay and leave per department, the largest first."""
    data = employees.assign(yearly_pay=employees["hourly_rate"] * HOURS_PER_YEAR)
    result = data.groupby("department", as_index=False).agg(
        employees=("employee_id", "count"), hourly_rate=("hourly_rate", "mean"), yearly_pay=("yearly_pay", "sum"),
        vacation_hours=("vacation_hours", "mean"), sick_leave_hours=("sick_leave_hours", "mean"))
    return result.sort_values(["employees", "department"], ascending=[False, True], ignore_index=True)


def staff_summary(employees: pd.DataFrame, today: pd.Timestamp) -> dict[str, float | int]:
    """Return the headline figures. Pay is an estimate: hourly rate x 2,080 hours."""
    return {
        "employees": len(employees),
        "departments": int(employees["department"].nunique()),
        "yearly_pay": float(employees["hourly_rate"].sum() * HOURS_PER_YEAR),
        "hourly_rate": float(employees["hourly_rate"].mean()),
        "years_employed": float(((today - employees["hire_date"]).dt.days / 365.25).mean()),
    }


def other_yearly_pay(employees: pd.DataFrame) -> float:
    """Return the estimated yearly pay of everyone outside production."""
    outside = ~employees["department"].isin(PRODUCTION_DEPARTMENTS)
    return float(employees.loc[outside, "hourly_rate"].sum() * HOURS_PER_YEAR)
