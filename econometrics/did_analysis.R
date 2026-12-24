# Difference-in-Differences Analysis in R
# Uses sample program evaluation data
#
# Requirements: tidyverse
#
# Run with Rscript, or source it from this folder.

library(tidyverse)

# Load data
script <- sub("^--file=", "", grep("^--file=", commandArgs(FALSE), value = TRUE))
data_path <- file.path(if (length(script)) dirname(script[1]) else ".",
                       "sample_program_data.csv")
df <- read_csv(data_path, show_col_types = FALSE)

# Basic DiD estimation
cat("=== Basic DiD ===\n")
did_model <- lm(outcome ~ treatment + post + treatment:post, data = df)
summary(did_model)

att <- coef(did_model)["treatment:post"]
cat(sprintf("\nATT (interaction coefficient): %.2f\n", att))

# DiD with covariates
cat("\n=== DiD with Covariates ===\n")
did_cov <- lm(outcome ~ treatment + post + treatment:post + age + female + education_years,
               data = df)
summary(did_cov)

# Group means for visual check
cat("\n=== Group Means ===\n")
df %>%
  group_by(treatment, post) %>%
  summarise(
    mean_outcome = mean(outcome),
    sd_outcome = sd(outcome),
    n = n(),
    .groups = "drop"
  ) %>%
  print()

# Group means before and after
means <- df %>%
  group_by(treatment, post) %>%
  summarise(outcome = mean(outcome), .groups = "drop")

ggplot(means, aes(x = factor(post, labels = c("Pre", "Post")),
                   y = outcome,
                   color = factor(treatment, labels = c("Control", "Treatment")),
                   group = treatment)) +
  geom_point(size = 3) +
  geom_line(linewidth = 1) +
  labs(x = "Period", y = "Outcome", color = "Group",
       title = "Difference-in-Differences") +
  theme_minimal()

ggsave("did_plot.png", width = 7, height = 4, dpi = 150)
cat("Saved: did_plot.png\n")
