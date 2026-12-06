import marimo

__generated_with = "0.25.1"
app = marimo.App()


@app.cell
def _():
    import marimo as mo

    return (mo,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ### The first stage of processing. Here we download latest human core metadata from Metalog (Or use specified in inputs)
    """)
    return


@app.cell
def _():
    import requests
    from gzip import GzipFile
    import pandas as pd
    from pathlib import Path
    import os


    def download_wide_latest() -> pd.DataFrame:
        with requests.get("https://metalog.embl.de//static/download/metadata/human_core_wide_latest.tsv.gz", stream=True) as req:
        # with requests.get("https://metalog.embl.de/api/samples/human.tsv", stream=True) as req:
            with GzipFile(fileobj=req.raw) as gzip:
                return pd.read_csv(gzip, delimiter="\t", low_memory=False) #type: ignore

    # def download_genomes() -> pd.DataFrame:
    #     with requests.get("https://black.embl.de/~fullam/spire/metadata/spire_v1_genome_metadata.tsv.gz", stream=True) as req:
    #     # with requests.get("https://metalog.embl.de/api/samples/human.tsv", stream=True) as req:
    #         with GzipFile(fileobj=req.raw) as gzip:
    #             return pd.read_csv(gzip, delimiter="\t", low_memory=False) #type: ignore


    inputs_path = Path("inputs")
    intr_path = Path("intermediates")
    output_path = Path("output")
    figures_path = output_path / "figures"

    os.makedirs(intr_path, exist_ok=True)
    os.makedirs(figures_path, exist_ok=True)

    # core_wide = download_wide_latest()
    # genomes = download_genomes()

    try:
        with open(inputs_path / "human_core.csv", "rb") as f:
            core_wide = pd.read_csv(f, low_memory=False)
            print("Loaded from file.")
    except FileNotFoundError:
        core_wide = download_wide_latest()
        print("Downloaded.")
    return core_wide, figures_path, intr_path, pd


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ### Scraping MAGs from SPIRE

    Currently, SPIRE doesn't expose complete metadata of all the genomes they host. The file they provide contains weird data, and many genomes are missing there although certainly present when searching manually. That's what we do here. This takes a while to complete, and you probably would need to change `concurrency` parameter to match your bandwidth and RAM capabilities (I used 128 with 32 GB). The scraped genomes are stored in the intermediate file `core_scraped_genomes.csv`. On following executions, that file is loaded.

    Issue: https://github.com/grp-bork/spire_contribute/issues/11

    Will take a while to complete.
    """)
    return


@app.cell
def _(core_wide, intr_path, pd):
    from src.spire_scraper import scrape_multiproc

    genomes_scraped_path = intr_path / "core_scraped_genomes.csv"

    if not genomes_scraped_path.is_file():
        genomes = scrape_multiproc(core_wide, concurrency=128)
        genomes.to_csv(genomes_scraped_path)
    else:
        genomes = pd.read_csv(genomes_scraped_path, low_memory=False)
    return (genomes,)


@app.cell
def _(genomes):
    genomes
    return


@app.cell
def _(genomes):
    min_completeness = 90
    max_contamination = 5

    random_state = 999

    # Filtering the genomes by the target
    hq_genomes = genomes[
        (genomes["completeness"] >= min_completeness) & 
        (genomes["contamination"] <= max_contamination)]\
        .sort_values(by="spire_id")
    hq_genomes
    return hq_genomes, random_state


@app.cell
def _(hq_genomes):
    trait_columns = ["sex", "age_years", "age_category", "weight_kg", "bmi", "height_cm", "diet", "smoker", "subject_disease_status", "intervention", "type_of_birth", "medication_with_parents", "medication"]
    sample_info_columns = ["doi", "sample_id", "sample_alias", "longitude", "latitude", "geographic_location", "subject_id", "spire_id"]

    target_package = "human-gut"
    target_material = "fecal material [ENVO:00002003]"
    target_age = (18, 90)

    # Filtering by the target age population and sample source. Including only necessary columns.
    hq_fitting_genomes = hq_genomes[
        (hq_genomes["age_years"].isna() != True) &
        (hq_genomes["environmental_package"] == target_package) &
        (hq_genomes["environment_material"] == target_material) &
        (hq_genomes["age_years"].between(*target_age))]
    hq_fitting_genomes = hq_fitting_genomes[trait_columns + sample_info_columns]
    hq_fitting_genomes
    return (hq_fitting_genomes,)


@app.cell
def _(hq_fitting_genomes, random_state):
    # Selecting random hq genome from subject, picking sample it came from.
    # The reason this particular block looks so weird is because I had to do
    # data operations in the order that would bring the index the same as when I've
    # been originally doing when writing thesis. In short, I have to do this way so that
    # the result is *exactly* the same as you would observe in the thesis, apart from Table 3 ofc.


    sample_aliases = hq_fitting_genomes\
        .groupby("subject_id")\
        .sample(1, random_state=random_state)["sample_alias"]
    hq_genomes_dedup_samples = hq_fitting_genomes[hq_fitting_genomes["sample_alias"].isin(sample_aliases)]

    deduplicated_samples = hq_genomes_dedup_samples.groupby("sample_alias").first()
    deduplicated_samples
    return deduplicated_samples, hq_genomes_dedup_samples


@app.cell
def _(deduplicated_samples, pd, random_state):
    # Two ways to do that. 
    # To have original thesis results, use get_original_balanced_sample. 
    # balance_sex behaves better because it retains the index and thus the order of dataframe.

    def balance_sex(group):
        counts = group["sex"].value_counts()
        nice_count = counts.min() if len(counts) == 2 else 0
        return group.groupby("sex").sample(n=nice_count, random_state=random_state)


    def get_original_balanced_sample(group: pd.DataFrame):
        males_count = len(group[group["sex"] == "male"])
        females_count = len(group[group["sex"] == "female"])

        nice_count = min(males_count, females_count)

        return pd.concat([
            group[group["sex"] == "male"].sample(nice_count, random_state=random_state),
            group[group["sex"] == "female"].sample(nice_count, random_state=random_state),
        ])


    # balancing by sex.
    balanced_samples_df = deduplicated_samples\
        .groupby("geographic_location")\
        .apply(get_original_balanced_sample)\
        .reset_index(level=0)\
        .sort_values(by="spire_id")
    balanced_samples_df

    # balanced_samples_df: pd.DataFrame = deduplicated_samples\
    #     .groupby("geographic_location")\
    #     .apply(balance_sex)\
    #     .reset_index(level=0) \
    #     .sort_values(by="spire_id")
    # balanced_samples_df
    return (balanced_samples_df,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ### Supplementary Table 1
    """)
    return


@app.cell
def _(deduplicated_samples, hq_genomes_dedup_samples, pd):
    grouping = deduplicated_samples\
        .groupby("geographic_location")\
        .size()

    participants_column = "Participants"

    all_goods = hq_genomes_dedup_samples.groupby("geographic_location")
    supplementary_table_1 = pd.DataFrame(grouping, columns=[participants_column])

    males_column = "Males"
    females_column = "Females"
    mags_column = "Mags"
    mags_per_sample_column = "Mags per sample"

    supplementary_table_1[[males_column, females_column]] = deduplicated_samples\
        .groupby("geographic_location")["sex"]\
        .value_counts()\
        .unstack(fill_value=0)[["male", "female"]]
    supplementary_table_1[mags_column] = all_goods.size()
    supplementary_table_1[mags_per_sample_column] = hq_genomes_dedup_samples\
        .groupby(["geographic_location", "sample_alias"])\
        .size()\
        .groupby("geographic_location")\
        .apply(lambda x: f"{x.mean():.2f} ± {x.std():.2f}")
    supplementary_table_1.index = supplementary_table_1.index.rename("Country")

    supplementary_table_1.sort_values(by=participants_column, ascending=False).head(15)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ### Table 2
    """)
    return


@app.cell
def _(balanced_samples_df, pd):
    country_grouping = balanced_samples_df.groupby("geographic_location")

    table_2 = pd.DataFrame(
        balanced_samples_df\
            .reset_index()\
            .groupby(["geographic_location", "sample_alias"])\
            .size()\
            .unstack(0)\
            .sum(), columns=["Samples count"])
    table_2["Participant age"] = country_grouping["age_years"].apply(lambda x: f"{x.mean():.1f} ± {x.std():.1f}")
    table_2["Male%"] = (country_grouping["sex"].value_counts().unstack()["male"] / country_grouping.size())\
        .apply(lambda x: f"{x * 100:.1f}")
    table_2.index = table_2.index.rename("Country")
    table_2.sort_values("Samples count", ascending=False)
    return


@app.cell
def _(balanced_samples_df, hq_genomes_dedup_samples):
    hq_balanced_genomes = hq_genomes_dedup_samples[hq_genomes_dedup_samples["sample_alias"].isin(balanced_samples_df.index)]
    hq_balanced_genomes
    return (hq_balanced_genomes,)


@app.cell
def _(hq_balanced_genomes):
    picked_countries = ["China", "Netherlands", "USA"]

    hq_picked_genomes = hq_balanced_genomes[hq_balanced_genomes["geographic_location"].isin(picked_countries)]
    hq_picked_genomes
    return hq_picked_genomes, picked_countries


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ### Population structure panel
    """)
    return


@app.cell
def _(balanced_samples_df, figures_path, picked_countries):
    from src.figures import create_pyramid_panel


    # Pyramid in thesis might differ slightly due to the way binning for pyramids was done in the old code...
    # I used when rendering that pic for thesis. That code was breaking in some scenarios,
    # so I changed it. It doesn't impact analysis downstream.
    create_pyramid_panel(
        figures_path / "pyramid_panel.svg", 
        balanced_samples_df, 
        picked_countries)
    return


@app.cell
def _(hq_picked_genomes, intr_path):
    mags_to_classify_path = intr_path / "mags_to_classify.csv"

    hq_picked_genomes.to_csv(mags_to_classify_path, index=False)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ### Downloading the MAGs themselves from SPIRE.
    Probably tune `concurrency` here too. It should probably be similar to the one used for scraping the metadata. Will take a while to complete.
    """)
    return


@app.cell
def _(hq_picked_genomes, intr_path):
    from src.spire_downloader import fetch_mags


    mag_files = intr_path / "mags"

    mags_to_download = hq_picked_genomes["spire_id"]

    mags_to_download = mags_to_download[mags_to_download.apply(lambda x: not (mag_files / f"{x}.fa").is_file())]

    fetch_mags(mags_to_download, mag_files, 128)
    return


if __name__ == "__main__":
    app.run()
