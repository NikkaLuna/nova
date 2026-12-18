from .screening import JobInput


def sample_jobs():
    featured = [
        ("Applied AI Engineer", "Northline Labs", 130, 155, 94,
         "Build Python services and LangChain workflows for document automation. Participate in the on-call rotation.",
         "The fixture profile shows Python and LangChain experience.", "Check the on-call rotation."),
        ("Python Backend Engineer", "Juniper Harbor", 125, 145, 91,
         "Develop and maintain Python APIs for customer-facing services.",
         "Python API development aligns with the fixture profile.", None),
        ("Integration Engineer", "Cedar Loop", 120, 140, 87,
         "Design Python integrations and maintain reliable event processing.",
         "The fixture profile includes Python integrations.", None),
        ("AI Automation Engineer", "Meridian Grove", 132, 158, 85,
         "Build AI workflows and automate operations using Python.",
         "Python workflow automation is a fixture strength.", None),
        ("Data Platform Engineer", "Slate River", 120, 142, 82,
         "Own Python ingestion services and data quality tooling.",
         "Python ingestion matches the fixture profile.", None),
    ]
    for index, (title, company, low, high, score, description, rationale, warning) in enumerate(featured):
        yield f"sample-{index + 1}", JobInput(
            title=title, company=company, workplace="remote", texas="allowed", employment="permanent",
            salary_min=low * 100_000, salary_max=high * 100_000, description=description,
        ), score, rationale, warning, "new"

    cases = [
        ("Platform Engineer", "Post Oak Systems", "hybrid", "allowed", "permanent", 125000, 145000,
         "Build Python services. Work from the Austin office three days each week."),
        ("Backend Engineer", "Blue Mesa", "remote", "excluded", "permanent", 125000, 145000,
         "Build Python APIs. Remote applicants in Texas are ineligible."),
        ("API Engineer", "Elm Point", "remote", "allowed", "permanent", 95000, 109999,
         "Maintain Python APIs. Annual salary tops out at $109,999."),
        ("Integration Developer", "Ridge & Lake", "remote", "allowed", "permanent", 100000, 135000,
         "Build Python integrations. Annual salary range is $100,000–$135,000."),
        ("Python Services Engineer", "Aster Harbor", "remote", "allowed", "permanent", None, None,
         "Build Python services. Compensation has not been published."),
        ("Automation Contractor", "Silver Fern", "remote", "allowed", "contract", 125000, 145000,
         "Six-month standard contract to maintain Python automations."),
        ("Integration Specialist", "Cloud Reed", "remote", "allowed", "contract_to_hire", 125000, 145000,
         "Contract-to-hire role building reusable integrations."),
    ]
    for index, (title, company, workplace, texas, employment, low, high, description) in enumerate(cases):
        yield f"edge-{index + 1}", JobInput(
            title=title, company=company, workplace=workplace, texas=texas, employment=employment,
            salary_min=low * 100 if low is not None else None,
            salary_max=high * 100 if high is not None else None, description=description,
        ), None, None, None, "new"

    for index, (title, company) in enumerate([
        ("Backend Developer", "Acorn Field"), ("Technical Lead", "Violet Ridge"),
        ("Data Engineer", "Clearwater Bay"), ("Python Engineer", "Rainstone"),
        ("AI Workflow Engineer", "Lunar Grove"), ("Services Engineer", "Willow Point"),
        ("Data Integration Engineer", "Stone Pine"), ("API Developer", "Fox Run"),
    ]):
        yield f"saved-{index + 1}", JobInput(
            title=title, company=company, workplace="remote", texas="allowed", employment="permanent",
            salary_min=12_500_000, salary_max=14_500_000,
            description="Build and maintain Python services for internal teams.",
        ), None, None, None, "saved"
