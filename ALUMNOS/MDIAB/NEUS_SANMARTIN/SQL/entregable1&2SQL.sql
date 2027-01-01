CREATE TABLE departamentos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL
);

CREATE TABLE empleados (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    email VARCHAR(150) UNIQUE,
    salario NUMERIC(10, 2),
    departamento_id BIGINT REFERENCES departamentos(id)
);

CREATE TABLE proyectos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    fecha_inicio DATE,
    departamento_id BIGINT REFERENCES departamentos(id)
);

INSERT INTO departamentos (nombre) VALUES
    ('Ventas'),
    ('Tecnología'),
    ('Legal'),
    ('I+D');

INSERT INTO empleados (nombre, email, salario, departamento_id)
VALUES
    ('Ana',   'ana@empresa.com',   52000, 2),
    ('Luis',  'luis@empresa.com',  38000, 2),
    ('Marta', 'marta@empresa.com', 45000, 1),
    ('Pablo', 'pablo@empresa.com', 31000, 1),
    ('Sara',  'sara@empresa.com',  29000, NULL);

INSERT INTO proyectos (nombre, fecha_inicio, departamento_id)
VALUES
    ('Web nueva',          '2026-09-01', 2),
    ('App móvil',          '2026-11-15', 2),
    ('Campaña de verano',  '2027-05-01', 1);

-- Empleados sin departamento
SELECT *
FROM empleados
WHERE departamento_id IS NULL;

-- INNER JOIN
SELECT
    e.nombre AS empleado,
    d.nombre AS departamento
FROM empleados e
INNER JOIN departamentos d
    ON e.departamento_id = d.id;

-- LEFT JOIN
SELECT
    e.nombre AS empleado,
    d.nombre AS departamento
FROM empleados e
LEFT JOIN departamentos d
    ON e.departamento_id = d.id;

-- FULL OUTER JOIN
SELECT
    e.nombre AS empleado,
    d.nombre AS departamento
FROM empleados e
FULL OUTER JOIN departamentos d
    ON e.departamento_id = d.id;

-- FULL OUTER JOIN: solo filas sin coincidencia
SELECT
    e.nombre AS empleado,
    d.nombre AS departamento
FROM empleados e
FULL OUTER JOIN departamentos d
    ON e.departamento_id = d.id
WHERE e.id IS NULL OR d.id IS NULL;

-- Empleados con salario inferior a la media
SELECT *
FROM empleados
WHERE salario < (SELECT AVG(salario) FROM empleados);

-- Empleado con el salario máximo
SELECT *
FROM empleados
WHERE salario = (SELECT MAX(salario) FROM empleados);

-- Empleados del departamento de Tecnología
SELECT *
FROM empleados
WHERE departamento_id = (
    SELECT id
    FROM departamentos
    WHERE nombre = 'Tecnología'
);