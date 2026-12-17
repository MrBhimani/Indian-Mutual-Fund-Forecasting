"""Shared model code: design matrices, the model ladder and fit/predict (used by mf_03 and mf_05)."""
import inspect

import numpy as np
from catboost import CatBoostRegressor
from lightgbm import LGBMRegressor
from sklearn.compose import ColumnTransformer, TransformedTargetRegressor
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import ElasticNetCV, LassoCV, LinearRegression, RidgeCV
from sklearn.model_selection import TimeSeriesSplit
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, QuantileTransformer, StandardScaler
from sklearn.tree import DecisionTreeRegressor
from xgboost import XGBRegressor

from mf_config import SEED, PLAN

CATS = ["broad_class", "scheme_category", "fund_house"] + (["plan"] if PLAN == "both" else [])
SLOW = {"Random Forest", "Extra Trees", "CatBoost", "MLP", "Decision Tree"}


def numeric_features(panel):
    return [c for c in panel.columns if panel[c].dtype == "float32" and not c.startswith(("y_", "peer_med_"))]


def codes_np(d, cols, fill=None):
    """Numeric matrix with category codes (NaN for missing categories)."""
    x = d[cols].copy()
    for c in CATS:
        if c in x:
            x[c] = x[c].cat.codes.astype("float32").replace(-1, np.nan)
    x = x.astype("float32")
    return x.fillna(fill) if fill is not None else x


def clip3(z):
    return np.clip(z, -3.0, 3.0)


class Design:
    """Fits preprocessing on the training rows. Linear models and the MLP get rank-gaussian features capped
    at +/-3, which keeps them stable when test-period values (e.g. macro levels) fall outside the training range."""

    def __init__(self, tr, num):
        self.num = [c for c in num if tr[c].notna().any()]
        self.feats = CATS + self.num
        self.lin = ColumnTransformer([
            ("num", Pipeline([("imp", SimpleImputer(strategy="median", add_indicator=True)),
                              ("q", QuantileTransformer(n_quantiles=200, output_distribution="normal",
                                                        subsample=200_000, random_state=SEED)),
                              ("cap", FunctionTransformer(clip3))]), self.num),
            ("cat", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=30,
                                  sparse_output=False), CATS)])
        self.lin.fit(tr[self.feats])

    def linear(self, d):
        return self.lin.transform(d[self.feats]).astype("float32")

    def tree_df(self, d):                  # category dtype kept (LightGBM, XGBoost)
        return d[self.feats]

    def tree_np(self, d, fill=None):       # numeric codes (sklearn trees, CatBoost)
        return codes_np(d, self.feats, fill)


def n_alphas(cls, n=30):   # scikit-learn renamed n_alphas -> alphas in 1.7
    return {"n_alphas": n} if "n_alphas" in inspect.signature(cls).parameters else {"alphas": n}


def base_models(n_rows, fast=False, max_train_rows=250_000):
    sub = min(1.0, max_train_rows / max(n_rows, 1))
    tscv = TimeSeriesSplit(3)
    m = {
        "Linear Regression": ("lin", LinearRegression()),
        "Ridge": ("lin", RidgeCV(alphas=np.logspace(-2, 5, 15), cv=tscv)),   # penalty chosen forward in time
        "Lasso": ("lin", LassoCV(**n_alphas(LassoCV), cv=tscv, max_iter=5000, n_jobs=-1)),
        "ElasticNet": ("lin", ElasticNetCV(l1_ratio=[0.2, 0.5, 0.8], **n_alphas(ElasticNetCV), cv=tscv,
                                           max_iter=5000, n_jobs=-1)),
        "Decision Tree": ("np", DecisionTreeRegressor(max_depth=8, min_samples_leaf=50, random_state=SEED)),
        "Random Forest": ("np", RandomForestRegressor(n_estimators=300, max_depth=14, min_samples_leaf=20,
                                                      max_features=0.33, max_samples=0.5 * sub,
                                                      n_jobs=-1, random_state=SEED)),
        "Extra Trees": ("np", ExtraTreesRegressor(n_estimators=300, max_depth=16, min_samples_leaf=20,
                                                  max_features=0.5, bootstrap=True, max_samples=0.5 * sub,
                                                  n_jobs=-1, random_state=SEED)),
        "Gradient Boosting": ("hgb", HistGradientBoostingRegressor(
            max_iter=500, learning_rate=0.05, max_leaf_nodes=31, min_samples_leaf=50,
            l2_regularization=1.0, early_stopping=False, random_state=SEED)),
        "XGBoost": ("df", XGBRegressor(n_estimators=600, learning_rate=0.03, max_depth=6, subsample=0.8,
                                       colsample_bytree=0.7, min_child_weight=20, reg_lambda=1.0,
                                       tree_method="hist", enable_categorical=True, max_cat_to_onehot=1,
                                       n_jobs=-1, random_state=SEED)),
        "LightGBM": ("df", LGBMRegressor(n_estimators=600, learning_rate=0.03, num_leaves=63,
                                         min_child_samples=50, subsample=0.8, subsample_freq=1,
                                         colsample_bytree=0.7, reg_lambda=1.0, random_state=SEED,
                                         verbose=-1)),
        "CatBoost": ("cb", CatBoostRegressor(iterations=800, learning_rate=0.05, depth=6, l2_leaf_reg=3,
                                             random_seed=SEED, verbose=0, thread_count=-1,
                                             allow_writing_files=False)),
        "MLP": ("lin", TransformedTargetRegressor(
            regressor=MLPRegressor(hidden_layer_sizes=(64, 32), alpha=1e-2, batch_size=512,
                                   learning_rate_init=1e-3, early_stopping=True, max_iter=200,
                                   random_state=SEED),
            transformer=StandardScaler())),
    }
    if fast:
        m = {k: v for k, v in m.items() if k not in SLOW}
    return m


def fit_predict(kind, model, dz, tr, te, ytr):
    """Fit on rows tr, predict rows te (both DataFrames); returns predictions for te."""
    if kind == "lin":
        model.fit(dz.linear(tr), ytr)
        return model.predict(dz.linear(te))
    if kind == "np":
        model.fit(dz.tree_np(tr, -999), ytr)
        return model.predict(dz.tree_np(te, -999))
    if kind == "hgb":
        model.set_params(categorical_features=[c in CATS for c in dz.feats])
        model.fit(dz.tree_np(tr), ytr)
        return model.predict(dz.tree_np(te))
    if kind == "cb":
        xtr, xte = dz.tree_np(tr, -1), dz.tree_np(te, -1)
        for c in CATS:
            xtr[c], xte[c] = xtr[c].astype(int), xte[c].astype(int)
        model.fit(xtr, ytr, cat_features=CATS)
        return model.predict(xte)
    model.fit(dz.tree_df(tr), ytr)
    return model.predict(dz.tree_df(te))
